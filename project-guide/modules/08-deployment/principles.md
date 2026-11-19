# 08 部署与配置：原理文档

> 实现细节见 [implementation.md](implementation.md)。

## 1. 十二要素：配置与代码分离

项目的所有环境差异（用哪个模型、连哪个数据库、监听哪个端口、是否鉴权）都通过**环境变量**控制，
代码里没有任何环境相关的硬编码分支。这是 [Twelve-Factor App](https://12factor.net/) 中的“配置”原则：

- 同一份代码 / 同一个镜像，换一组环境变量就能在本地、Docker、CI 中运行；
- 密钥不进入代码仓库（`.env` 被忽略，只提交 `*.example` 模板）；
- `pydantic-settings` 负责类型校验：`PORT` 必须是整数，`LANGCHAIN_ENDPOINT` 必须是合法 URL，
  `SecretStr` 在日志和 repr 中会自动打码。

配置的优先级（从高到低）：进程环境变量（包括 Compose 的 `environment`）> `.env` 文件 > 代码默认值。
Compose 正是利用这个顺序，在容器内覆盖了本地 `.env` 中的 `HOST`、数据库类型等配置。

## 2. 容器化的价值

| 问题 | 容器化的解决方式 |
| --- | --- |
| “在我电脑上能跑” | 镜像固定了操作系统、Python 版本和依赖版本 |
| 安装 MySQL 很麻烦 | 一行 `image: mysql:8.4.10` 即可 |
| 多个组件的启动顺序 | `depends_on` + 健康检查 |
| 数据持久化 | 命名卷与容器生命周期解耦 |

## 3. 依赖编排：健康检查驱动的启动顺序

`depends_on` 只写服务名时，只保证“对方容器已启动”，不保证“对方能提供服务”。MySQL 容器启动后，
还需要十几秒初始化，这时连接会失败。Compose 提供三种条件：

| 条件 | 含义 | 本项目用法 |
| --- | --- | --- |
| `service_started` | 容器已启动 | — |
| `service_healthy` | 健康检查已通过 | 等 MySQL 可以 ping 通；等 Agent 的 `/ready` 能查到订单 |
| `service_completed_successfully` | 一次性任务以退出码 0 结束 | 等数据迁移完成 |

由此形成一条**逐级就绪**的链：

```text
MySQL 能 ping 通 → 迁移成功退出 → Agent 能查询订单表 → 前端启动
```

任何一环失败，下游都不会启动，问题会暴露在最靠近根因的地方（例如迁移日志），
而不是表现为“页面报 500”这种远离根因的现象。

## 4. 一次性初始化任务（Init Job）模式

`mysql_loader` 是一个“运行完就退出”的容器，复用后端镜像，只是换了启动命令。这种模式（类似 Kubernetes
的 Job / initContainer）的好处是：

- 迁移逻辑不混进服务的启动代码，职责清晰；
- 服务多副本时，迁移也只会执行一次；
- 迁移脚本本身是幂等的（哈希比对），所以每次 `up` 时都执行也没有关系。

## 5. 数据持久化：命名卷

| 卷 | 内容 | 为什么需要持久化 |
| --- | --- | --- |
| `mysql_data` | MySQL 数据文件 | 订单、工单 |
| `agent_runtime` | Checkpoint 数据库 | 重启后对话和挂起的审批仍然存在 |
| `rag_chroma` | 向量索引 | 避免每次启动都重新计算向量 |
| `embedding_models` | ONNX 模型 | 避免每次启动都重新下载约 90 MB 的模型 |

容器是“可抛弃的”，状态要放在卷里。这样可以随意 `docker compose up --build` 重建镜像，而不会丢失数据。

## 6. 镜像构建优化

### 6.1 层缓存

```dockerfile
COPY pyproject.toml uv.lock ./
RUN uv sync ...              # 只要锁文件不变，这一层就命中缓存
COPY src/... ./              # 改代码只会让这一层之后的层失效
```

把**变化少的**放在前面，**变化多的**放在后面。改一行代码后重新构建只需要几秒，而不是重新安装全部依赖。

### 6.2 前后端分离镜像

前端镜像只安装 4 个依赖，不包含 LangChain、ONNX、数据库驱动。镜像体积更小，攻击面也更小。
一个镜像只做一件事，也更符合容器的设计理念。

## 7. 网络与安全边界

- **只绑定 127.0.0.1**：本机以外无法访问。对于没有开启鉴权的 `/database/*` 接口和使用默认密码的 MySQL，
  这是最主要的保护措施；
- **容器间使用服务名通信**：`MYSQL_HOST=mysql`、`AGENT_URL=http://agent_service:8080`，由 Compose 内置 DNS 解析；
- **默认密码只用于本地**：`.env.docker.example` 中明确写着“公开部署请使用强密码”。

README 的“安全与边界”一节也说明，这套 Compose 配置**不是生产部署方案**。生产环境还需要：
HTTPS、强制鉴权、密钥管理（如 Vault）、只读数据库账号、限流、日志收集、监控告警、备份恢复。

## 8. 进程管理

- **`init: true`**：容器的 PID 1 进程需要负责转发信号（SIGTERM）和回收子进程。Python 和 Streamlit 默认都不做这件事，
  tini 可以弥补，使 `docker compose down` 能够优雅停止服务；
- **`GRACEFUL_SHUTDOWN_TIMEOUT`**：uvicorn 收到停止信号后，会等待正在处理的请求完成；
- **Windows 脚本结束进程树**：`uv run` 是启动器，真正的 Python 是它的子进程，只结束父进程会留下监听端口的孤儿进程。
  `stop_demo.ps1` 递归结束子进程，并按端口和命令行做兜底清理。

## 9. 字符编码：一个跨平台的教训

Windows 的 PowerShell 和 cmd 历史上默认使用本地代码页（如 GBK / CP936），而 Python、HTTP、JSON、MySQL
都使用 UTF-8。Bug 003 中，中文在 PowerShell 管道中被转换成了 `?`，在到达服务之前就已经丢失。项目中的应对措施有：

| 位置 | 措施 |
| --- | --- |
| `.cmd` 脚本 | `chcp 65001` |
| Python HTTP 请求 | `json.dumps(ensure_ascii=False).encode("utf-8")` + `charset=utf-8` |
| 文件读写 | 显式指定 `encoding="utf-8"` |
| MySQL | 服务端、表、连接全部使用 `utf8mb4`（MySQL 的 `utf8` 实际上只支持 3 字节字符，无法存储 emoji 等字符） |

原则是：**在每一个边界上显式声明编码**，不要依赖平台默认值。

## 10. 可复现性

| 层面 | 手段 |
| --- | --- |
| Python 依赖 | `uv.lock` + `--frozen` |
| 基础镜像 | 固定 uv 和 Python 的小版本（`0.11.26-python3.12`）、MySQL 的补丁版本（`8.4.10`） |
| 数据 | 导入脚本是确定性的，迁移以内容哈希作为版本 |
| 知识库索引 | 以内容指纹判断是否需要重建 |
| 评测 | 固定评测集，结果以 JSON 形式提交到仓库 |

可复现性是可调试、可评测的前提：任何人拉取代码后，都应该能得到相同的结果。
