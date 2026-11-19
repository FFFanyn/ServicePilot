# 08 部署与配置：实现文档

> 涉及文件：`compose.yaml`、`docker/Dockerfile.service`、`docker/Dockerfile.app`、`.env*.example`、
> `scripts/*.ps1|*.cmd`、`pyproject.toml`、`uv.lock`、`.github/workflows/`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 两种运行形态

| | 本地离线演示 | Docker 完整部署 |
| --- | --- | --- |
| 进程 | 2 个本机进程：FastAPI、Streamlit | 5 个容器 |
| 业务库 | SQLite（`data/customer_support.db`，Olist 订单则使用 `data/olist_support.db`） | MySQL 8.4 |
| Checkpoint | `data/checkpoints.db` | 卷 `agent_runtime` 中的 `/app/runtime/checkpoints.db` |
| 入口 | `setup_demo.cmd` → `start_demo.cmd` → `stop_demo.cmd` | `start_docker.cmd` → `verify_docker.cmd` → `stop_docker.cmd` |

## 2. 环境配置文件

| 文件 | 用途 | 关键内容 |
| --- | --- | --- |
| `.env.example` | 上游的完整配置模板 | 各家模型的 Key、数据库、追踪、语音 |
| `.env.mock.example` | **离线新手模式**（`setup_demo` 会复制为 `.env`） | `USE_FAKE_MODEL=true`、`CUSTOMER_SUPPORT_MODE=mock`、`SQLITE_DB_PATH=data/checkpoints.db`、`HOST=127.0.0.1` |
| `.env.qwen.example` | 在线 Qwen 模式参考 | `CUSTOMER_SUPPORT_MODE=auto`、`DASHSCOPE_API_KEY/BASE_URL/MODEL`；同时保留 `USE_FAKE_MODEL=true`，满足 Settings 的检查 |
| `.env.docker.example` | Compose 变量参考 | `MYSQL_ROOT_PASSWORD`、`MYSQL_USER/PASSWORD/DATABASE`、`MYSQL_EXPOSED_PORT` |

`.env` 被 `.gitignore` 忽略。**真实的 Key 只写在本机的 `.env` 中。**

## 3. 本地离线演示（Windows 脚本）

### 3.1 `setup_demo.ps1`（5 步）

```text
[1/5] uv python install 3.12；uv sync --frozen
[2/5] .env 不存在时，从 .env.mock.example 复制
[3/5] 初始化演示 SQLite（3 笔订单）
[4/5] 运行 evaluate_rag.py（首次运行会下载约 90 MB 的 BGE 模型并建立 Chroma 索引）
[5/5] pytest tests/customer_support -q
```

### 3.2 `start_demo.ps1`

1. 如果 `:8080/health` 不通，就用 `Start-Process` 在后台启动 `uv run python src/run_service.py`，
   日志重定向到 `data/logs/service.{out,err}.log`，PID 写入 `data/logs/service.pid`；
2. 最多轮询 30 秒等待健康检查通过，超时就打印错误日志的最后 50 行；
3. 用同样的方式启动 Streamlit（`:8501/_stcore/health`）；
4. 打开浏览器。

### 3.3 `stop_demo.ps1`

读取 PID 文件，**递归结束整个进程树**（`uv run` 会派生 Python 子进程，只结束 uv 会留下孤儿进程）；
然后检查 8080 和 8501 端口上是否还有命令行包含 `run_service.py` 或 `streamlit_app.py` 的残留进程，有就清理掉。

### 3.4 Linux / WSL / macOS 下的等价命令

脚本只提供了 Windows 版本。在类 Unix 系统上可以手动执行：

```bash
uv sync --frozen
```

```bash
cp .env.mock.example .env
```

```bash
PYTHONPATH=src uv run python -c "from customer_support.store import initialize_database; print(initialize_database())"
```

```bash
uv run python scripts/evaluate_rag.py
```

```bash
uv run python src/run_service.py
```

另开一个终端：

```bash
uv run streamlit run src/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

再开一个终端运行验收：

```bash
uv run python scripts/demo_check.py
```

实测提示（WSL2）：

- 服务启动需要导入全部 11 个 Agent 的依赖，冷启动可能超过 1 分钟。看到日志中的
  `Application startup complete.` 后再发请求；
- 如果终端设置了 `http_proxy` / `HTTPS_PROXY`，请求 `127.0.0.1` 也可能被代理拦截，返回空响应，
  `demo_check.py` 会误报“FastAPI 尚未启动”。先设置 `export NO_PROXY=127.0.0.1,localhost` 再运行。

## 4. Docker 镜像

两个镜像都基于 `ghcr.io/astral-sh/uv:0.11.26-python3.12-trixie-slim`，
并设置 `UV_PROJECT_ENVIRONMENT=/usr/local/`（把依赖直接装进系统 Python）、`UV_COMPILE_BYTECODE=1`。

| | `Dockerfile.service`（后端） | `Dockerfile.app`（前端） |
| --- | --- | --- |
| 依赖 | `uv sync --frozen --no-install-project --no-dev`（全部运行时依赖） | `uv sync --frozen --only-group client`（仅 httpx、pydantic、dotenv、streamlit） |
| 代码 | `agents/ core/ customer_support/ memory/ schema/ service/ run_service.py`、迁移脚本、`data/policies/` | `client/ schema/ voice/ streamlit_app.py mysql_browser.py` |
| 端口 | 8080 | 8501 |
| 启动命令 | `python run_service.py` | `streamlit run streamlit_app.py --server.address=0.0.0.0` |

两个镜像都**先复制 `pyproject.toml` 和 `uv.lock` 并安装依赖，再复制源码**，以利用 Docker 层缓存。
代码被复制到 `/app/` 根目录（没有 `src/` 这一层），所以 `import core` 等写法可以直接生效。

## 5. `compose.yaml`：5 个服务

```mermaid
flowchart LR
    MYSQL["mysql<br/>mysql:8.4.10<br/>127.0.0.1:3306"] -->|service_healthy| LOADER["mysql_loader<br/>一次性迁移<br/>restart: no"]
    MYSQL -->|service_healthy| AGENT
    LOADER -->|service_completed_successfully| AGENT["agent_service<br/>127.0.0.1:8080<br/>healthcheck: /ready"]
    AGENT -->|service_healthy| APP["streamlit_app<br/>127.0.0.1:8501"]
    AGENT -->|service_healthy| BROWSER["db_browser<br/>127.0.0.1:8081"]
```

| 服务 | 镜像 | 要点 |
| --- | --- | --- |
| `mysql` | `mysql:8.4.10` | `utf8mb4` / `utf8mb4_0900_ai_ci`；`TZ=Asia/Shanghai`；数据卷 `mysql_data`；健康检查使用 `mysqladmin ping`（间隔 5 秒，重试 30 次） |
| `mysql_loader` | 后端镜像 | 执行 `migrate_sqlite_to_mysql.py --source /import/olist_support.db`；以只读方式挂载宿主机的 `./data/olist_support.db` |
| `agent_service` | 后端镜像 | 先读 `env_file: .env`，再由 `environment` 覆盖：`HOST=0.0.0.0`、`BUSINESS_DATABASE_TYPE=mysql`、`MYSQL_HOST=mysql`、`SQLITE_DB_PATH=/app/runtime/checkpoints.db`；挂载 3 个卷（`agent_runtime`、`rag_chroma`、`embedding_models`）；`start_period: 60s`（首次需要下载模型） |
| `streamlit_app` | 前端镜像 | `AGENT_URL=http://agent_service:8080` |
| `db_browser` | 前端镜像 | `streamlit run mysql_browser.py --server.port=8081` |

公共设置：

- **所有端口都只绑定 `127.0.0.1`**，局域网中的其他机器无法访问；
- `init: true`：容器内使用 tini 作为 PID 1，负责转发信号和回收僵尸进程；
- `restart: unless-stopped`（loader 除外）；
- `develop.watch`：`docker compose watch` 时，把 `src/` 下对应目录同步到容器的 `/app/...` 并重启服务。

命名卷：`mysql_data`、`agent_runtime`、`rag_chroma`、`embedding_models`。`docker compose down` 会保留这些卷，
`down -v` 才会删除。

### 5.1 部署前提与常见问题

1. **必须先在宿主机生成 `data/olist_support.db`**（需要先下载 Olist CSV 到 `data/raw/olist/`，再运行
   `scripts/import_olist.py`）。仓库中不包含原始数据，也不包含生成的数据库。
   如果这个文件不存在，Docker 会在宿主机创建一个**同名目录**来完成绑定挂载，迁移随之失败，
   `agent_service` 也不会启动；
2. **必须存在 `.env`**（`env_file` 要求文件存在），离线模式下可以直接复制 `.env.mock.example`；
3. 本地 `.env` 中的 `HOST=127.0.0.1` 会被 Compose 的 `environment: HOST: 0.0.0.0` 覆盖，不影响容器内的监听；
4. Windows 的 `.cmd` 脚本以 `chcp 65001` 开头，把控制台切换为 UTF-8，避免中文输出乱码。

## 6. 依赖管理

- `pyproject.toml` 声明依赖，`uv.lock` 锁定精确版本，安装时使用 `uv sync --frozen`（锁文件与声明不一致时直接报错）；
- 依赖组：`dev`（pytest、ruff、mypy 等）、`client`（前端最小依赖）；
- 本项目新增的依赖主要是 `fastembed`、`onnxruntime`、`langchain-chroma`、`pymysql`、`pandas`、`pyarrow`；
- `requires-python = ">=3.12,<3.15"`，CI 覆盖 3.12、3.13、3.14。

## 7. 其他配置文件

| 文件 | 作用 |
| --- | --- |
| `.pre-commit-config.yaml` | 提交前执行 ruff 等检查 |
| `codecov.yml` | 覆盖率上报配置 |
| `langgraph.json` | LangGraph CLI / Studio 配置（上游遗留，只注册了 research_assistant） |
| `.github/workflows/deploy.yml` | 上游的 Azure 部署流水线 |
| `.dockerignore` | 构建上下文排除项 |
| `privatecredentials/` | 上游“基于文件的凭据”机制使用的目录（见 `docs/File_Based_Credentials.md`） |
