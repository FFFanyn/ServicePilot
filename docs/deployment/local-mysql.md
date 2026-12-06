# 本地 MySQL 与应用运行

项目直接运行本机 Python 进程，并连接已安装、已启动的本地 MySQL。
业务数据库与图检查点分开：BUSINESS_DATABASE_TYPE=mysql 控制订单/工单；
DATABASE_TYPE=sqlite 控制图会话检查点。

## 1. 准备配置

复制 .env.deepseek.example 为 .env，填写 DeepSeek 密钥与本地连接参数：

```dotenv
DEEPSEEK_API_KEY=填写你的密钥
BUSINESS_DATABASE_TYPE=mysql
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=ecommerce_support
MYSQL_USER=support_app
MYSQL_PASSWORD=填写你的数据库密码
APPROVAL_SIGNING_SECRET=填写独立随机密钥（至少32字节）
APPROVAL_TOKEN_TTL_SECONDS=60
DATABASE_TYPE=sqlite
SQLITE_DB_PATH=data/checkpoints.db
HOST=127.0.0.1
PORT=8080
AGENT_URL=http://127.0.0.1:8080
```

审批令牌密钥与数据库密码、模型密钥分开；可使用 `python -c 'import secrets; print(secrets.token_urlsafe(48))'` 生成并仅写入本机 `.env`。工单确认需要密钥；缺失或长度不足时会拒绝执行。已有数据库执行 `uv run python scripts/init_mysql.py` 会以 `CREATE TABLE IF NOT EXISTS` 创建 `consumed_approval_tokens` 防重放表。令牌在服务进程内传递，仅用于演示，不替代真实用户身份认证；不要将密钥或令牌写入日志。

不要使用旧的 mysql 服务别名或 /app、/import 路径。项目不会自动启动或停止 MySQL。
使用当前 Python 进程可访问的主机和端口；Windows 与 WSL 分属不同环境时需核实连通地址。

## 2. 初始化数据库

数据库必须预先存在，连接账号需拥有该库的建表及数据读写权限。
如果已有完整 ecommerce_support 结构，可直接导入；新库先以管理员执行：

```sql
CREATE DATABASE IF NOT EXISTS ecommerce_support
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
```

在项目根目录执行以下命令（已使用 uv sync --frozen 安装依赖）：

```bash
uv run python scripts/init_mysql.py
uv run python scripts/import_olist.py --database ecommerce_support
```

init_mysql.py 提供原来的表结构和三笔演示订单，使用 CREATE TABLE IF NOT EXISTS、
INSERT IGNORE；不清空已有数据，也不负责自动升级旧表结构。
建表属于 DDL，不保证整个建表过程可事务回滚，失败后修复权限/连接再幂等重试。
CSV 导入保留事务回滚、重复快照跳过和关联工单保护，详情见
[数据导入说明](../data/olist-dataset.md)。不再需要中间 SQLite 快照迁移。

## 3. 启动与停止

Linux/WSL 或手动运行时，在三个终端分别执行：

```bash
uv run python src/run_service.py
uv run streamlit run src/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
uv run streamlit run src/mysql_browser.py --server.address 127.0.0.1 --server.port 8081
```

页面：聊天 http://127.0.0.1:8501；只读数据库 http://127.0.0.1:8081。
手动运行用 Ctrl+C 停止各终端。只读浏览页只在 MySQL 模式下有意义。

## 4. 验收与测试

```bash
uv run python scripts/verify_local.py
uv run pytest
uv run pytest tests/integration -v --run-integration
uv run python scripts/verify_deepseek.py
```

verify_local 只探测就绪、聊天页和 MySQL 模式下的数据接口/浏览器，不请求模型。
集成测试默认跳过，显式 --run-integration 才连接已运行的本地服务，可能产生模型费用。
verify_deepseek 请求真实模型、Olist 订单与政策检索，需事先完整导入样本订单。
AUTH_SECRET 与 AGENT_URL 从环境或 .env 获取；验收脚本不会自动创建服务。
默认单元测试无需 MySQL 实例，也不会请求真实模型。

## 5. 排查

先检查 MySQL 可连接，再检查 /ready；MySQL 模式必须已有 olist_orders 表。
确认配置文件使用本地地址；端口可按实际安装修改。
日志位于 logs/service.err.log、app.err.log、browser.err.log。
旧阅读讲义和已生成 PDF 属于历史实现快照；当前部署与数据入口以本文为准。
