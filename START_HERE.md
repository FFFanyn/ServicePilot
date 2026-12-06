# 从这里开始：电商智能客服与 RAG 知识库

你现在不需要懂 LangGraph、FastAPI、数据库。第一阶段的目标只有一个：

> 在浏览器中完成“查政策 → 查订单 → 判断退款 → 确认创建工单”。

## 第一次使用

先复制 `.env.deepseek.example` 为 `.env`，填写 `DEEPSEEK_API_KEY`。
本项目只运行真实 DeepSeek 客服，调用外部 API 会产生费用，缺少密钥无法启动。

在 WSL / Ubuntu 中进入项目目录，安装依赖：

```bash
cd /home/wunan/ecommerce-support-agent
uv sync --frozen
```

填写 .env 后可运行检索评测，首次会准备本地中文向量模型：

```bash
uv run python scripts/evaluate_rag.py
```

## 启动

分别在两个终端、同一项目目录执行：

```bash
uv run python src/run_service.py
```

```bash
uv run streamlit run src/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

浏览器访问 http://127.0.0.1:8501。每个终端保持运行，不会自动打开浏览器。

推荐依次输入：

```text
七天无理由退款有什么要求？
快递卡住好多天了，一直没有更新怎么办？
公司要报销，订单完成后二十天能补票吗？
查询订单 ORD1001，手机号后四位 8821
订单 ORD1002 能退款吗？手机号后四位 8821
订单 ORD1003 能退款吗？手机号后四位 8821
为 ORD1001 创建人工客服工单，手机号后四位 8821
确认
```

模拟数据只有一位用户，手机号后四位固定为 `8821`：

| 订单 | 状态 | 用途 |
| --- | --- | --- |
| `ORD1001` | 运输中 | 测物流和订单查询 |
| `ORD1002` | 签收 3 天、未拆封 | 测可以退款 |
| `ORD1003` | 签收 12 天、已拆封 | 测拒绝退款 |

## 自动验收

另开一个终端执行单元测试（不请求真实 API）：

```bash
uv run pytest tests/customer_support -q
```

测试通过表示确定性业务规则、工具调用和确认机制通过检查。真实模型效果需要另行在页面验证。

## 单独做 RAG 实验

```bash
uv run python scripts/evaluate_rag.py
```

你会看到三种检索方法的对比：

- `lexical`：只比较文字是否重合，速度快，但不理解同义表达；
- `dense`：用中文 Embedding 理解语义，再从 Chroma 找相近切片；
- `hybrid`：把两路结果按排名和重合强度融合。

评测集包含 64 条相关问题和 8 条越界问题。`Hit@1` 表示第一条结果答对的比例，
`Hit@3` 表示前三条中包含正确政策的比例；同时报告 MRR@3、越界拒答率和 P95 检索
延迟。逐题错误保存在 `evaluation/rag_report.json`。

单独运行 Agent 业务验收：

```bash
uv run python scripts/evaluate_agent.py
```

它验证确定性路由、退款规则、身份校验和工单幂等，详细结果写入
`evaluation/agent_report.json`。

## DeepSeek API 连接测试

在本地 `.env` 中配置 `DEEPSEEK_API_KEY`，可参考 `.env.deepseek.example`。
不要把真实密钥写入代码、示例文件或 Git。

```bash
python src/agents/customer_support_agent.py
```

连接测试会发送一条真实 API 请求。模型使用 `deepseek-flash`，创建工单仍需用户明确确认。
服务仅注册 `customer-support`，不存在离线模式和自动降级。

## 停止

```bash
# 在后端和页面所在终端分别按 Ctrl+C
```

## 本地 MySQL 运行

先安装并启动本地 MySQL，创建 ecommerce_support 数据库，在 .env 设置
BUSINESS_DATABASE_TYPE=mysql 和 MYSQL_* 连接参数，再执行：

```bash
uv run python scripts/init_mysql.py
uv run python scripts/import_olist.py --database ecommerce_support
```

[完整本地运行说明](docs/deployment/local-mysql.md)。
另开终端启动只读浏览器：

```bash
uv run streamlit run src/mysql_browser.py --server.address 127.0.0.1 --server.port 8081
```

按前面的“启动”步骤分别启动后端和聊天页；三个进程就绪后，在另一个终端验收：

```bash
uv run python scripts/verify_local.py
```
默认的小型演示仍可设置 BUSINESS_DATABASE_TYPE=sqlite。

## 报错怎么办

先查看启动终端的错误信息，并检查 .env、数据库连通性和端口占用。

手动启动时日志直接显示在各终端；需要文件日志时可使用：

```text
mkdir -p logs
uv run python src/run_service.py 2>&1 | tee logs/service.log
```

## 学习与问题记录

- [Bug 001：发票政策问题被错误路由到订单查询](docs/learning/bug-001-order-policy-routing.md)
- [Bug 002：Qwen Agent 接入后的事件处理错误](docs/learning/bug-002-qwen-agent-event-handling.md)
- [Bug 003：PowerShell 中文请求被编码成问号](docs/learning/bug-003-powershell-utf8-e2e.md)
- [Olist匿名真实电商数据说明](docs/data/olist-dataset.md)

## 这一阶段你已经学到了什么

- Git 仓库是项目代码的版本历史。
- uv 为项目建立独立 Python 环境并安装依赖。
- FastAPI 提供 HTTP 接口。
- LangGraph 保存对话状态，使“确认”能接着上一句话执行。
- SQLite 保存模拟订单和工单。
- Markdown 政策按标题解析并切成可检索片段。
- BGE 中文 Embedding 把问题和政策转换为 512 维向量。
- Chroma 将向量持久化到本地，避免每次启动重复建库。
- 混合检索融合语义召回与字符召回，并返回文件和章节引用。
- 小型评测集用 `Hit@1`、`Hit@3` 和平均延迟衡量效果。
- pytest 用固定输入验证固定输出，避免人工猜测程序是否正确。
