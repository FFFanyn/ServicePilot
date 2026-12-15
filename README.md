# 电商智能客服与工单协同 Agent

一个面向电商客服场景的 AI 应用工程项目，覆盖政策问答、订单查询、退款资格判断和
人工工单协同。项目基于 LangGraph、FastAPI、DeepSeek、Chroma 与 MySQL 构建，并重点
验证 RAG 效果、工具调用可靠性、写操作安全和本地服务化运行。

> 项目用于本地学习、测试和作品展示，未在真实生产环境上线，也不包含真实客户数据。

## 项目亮点

- 使用 LangGraph 和 DeepSeek Function Calling 编排政策检索、订单查询、退款判断、工单创建
  4 类工具，支持多轮对话、Checkpoint、Human-in-the-loop 确认与中断恢复。
- 构建覆盖 16 类电商政策的 BGE + Chroma 混合 RAG，融合词法检索和向量检索，并加入
  相关度拒答机制。
- 在 140 条固定用例上，混合检索（关闭重排）在 112 条正例中首位命中 107 条
  （95.54%），前三位覆盖全部正例。28 条负例中有 15 条返回空结果（53.57%）。
- 将 99,441 笔 Olist 匿名公开订单和 112,650 条订单明细迁移至 MySQL，使用外键、索引、
  批量写入与源文件 SHA-256 实现可重复、幂等的数据迁移。
- 对订单查询统一身份校验失败响应；工单写入同时使用 HITL 和幂等键，降低越权查询与
  重复写入风险。
- 通过本地初始化、CSV 直接导入、FastAPI/SSE 与 Streamlit 进程完成部署，
  MySQL 业务数据与 SQLite 对话检查点分开管理。

## 架构

```mermaid
flowchart LR
    U["用户 / Streamlit"] --> API["FastAPI + SSE"]
    API --> G["LangGraph Agent"]
    G --> LLM["DeepSeek"]
    G --> RAG["政策 RAG"]
    G --> TOOLS["订单 / 退款 / 工单工具"]
    RAG --> BGE["BGE Embedding"]
    RAG --> CHROMA["Chroma"]
    TOOLS --> MYSQL["MySQL"]
    G --> CP["SQLite Checkpoint"]
```

## 评测结果

### RAG 检索

2026 年 12 月 3 日使用[同一组 140 条用例](evaluation/rag_cases.json)评测四种方法。
下表取自[同一轮评测报告](evaluation/rag_with_rerank_20261203.json)。

| 方法 | Hit@1 | Hit@3 | MRR@3 | 负例空结果率 | P95 检索延迟 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 词法检索 | 91.96% | 97.32% | 94.35% | 28.57%（8/28） | 3.41 ms |
| 向量检索 | 90.18% | 100.00% | 94.94% | 53.57%（15/28） | 14.16 ms |
| 混合检索 | 95.54% | 100.00% | 97.62% | 53.57%（15/28） | 16.08 ms |
| 混合检索 + 重排 | 97.32% | 98.21% | 97.77% | 53.57%（15/28） | 603.75 ms |

Hit@1 和 Hit@3 分别统计 112 条正例中期望政策标题排在首位和前三位的比例。
MRR@3 取首次命中排名倒数的平均值，前三位未命中计 0。负例空结果率只统计
28 条负例中检索未返回候选的比例。P95 为本机预热后全部 140 次检索的第 95 百分位耗时，
不含冷启动和客服回答生成时间。

开启重排后，首位命中从 107 条增至 109 条，前三位命中从 112 条降至 110 条，
P95 延迟增至约 37.5 倍。示例配置默认关闭重排。

### 证据判断

在[单独的 DeepSeek 评测](evaluation/evidence_rag_analysis_20261203.md)中，关闭重排并取前两条候选。
混合检索曾返回候选的 13 条难负例均被判为证据不足。112 条正例中，98 条被判为充分、
12 条部分充分、2 条不足。正例只标注了期望标题，无法据此计算证据判断准确率。
两次评测的候选数量不同，不能将 15 条空结果和 13 条证据不足合并为端到端拒答率。

### Agent 业务验收

[确定性验收报告](evaluation/agent_report_router_refactor.json)记录了 **34/34 通过**，
其中路由 24 条、业务规则 4 条、身份校验 3 条、工单幂等 3 条。
以上评测均使用项目构造的固定样本，未测量线上客服回答准确率。

## 快速开始

WSL / Ubuntu 用户可从 [`START_HERE.md`](START_HERE.md) 开始。项目仅运行真实 DeepSeek 客服，
请先复制 `.env.deepseek.example` 为 `.env` 并填写 `DEEPSEEK_API_KEY`：

```bash
uv sync --frozen
uv run python src/run_service.py
```

另开一个终端启动聊天页面：

```bash
uv run streamlit run src/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

浏览器访问 <http://127.0.0.1:8501>；停止时在各终端按 Ctrl+C。

运行单元测试、四种检索方法对比和业务验收。新报告写入独立文件，保留历史结果。

```bash
uv run pytest tests/customer_support -q
uv run python scripts/evaluate_rag.py --with-rerank --report evaluation/rag_local.json
uv run python scripts/evaluate_agent.py --report evaluation/agent_local.json
```

模型固定使用 `deepseek-flash`，缺少密钥时启动失败，不会回退到离线回复。
不要将真实凭据提交到 Git。

## 本地 MySQL 运行

预先创建 ecommerce_support 数据库，填写 .env 中的 MYSQL_*，并设置
BUSINESS_DATABASE_TYPE=mysql。数据库初始化和 CSV 导入不需要模型密钥：

```bash
uv run python scripts/init_mysql.py
uv run python scripts/import_olist.py --database ecommerce_support
```

在独立终端启动后端、聊天页和只读浏览页后，执行 `uv run python scripts/verify_local.py` 验收。
详细说明见 [本地 MySQL 与应用运行](docs/deployment/local-mysql.md)。
真实服务集成测试默认跳过，显式执行 uv run pytest tests/integration --run-integration。

## 主要目录

```text
src/customer_support/    RAG、业务规则、订单与工单数据访问
src/agents/              LangGraph 客服 Agent 与工具路由
src/service/             FastAPI、SSE、鉴权与就绪检查
scripts/                 数据迁移、评测和部署验收脚本
tests/customer_support/  客服场景单元测试
evaluation/              固定评测集与结果
data/policies/           示例政策知识库
docs/                    数据、部署和问题排查记录
```

## 安全与边界

- `.env`、数据库、原始数据、模型缓存、Chroma 数据和本地日志均被 Git 忽略。
- Olist 数据为匿名公开数据；演示手机号后四位由匿名 ID 确定性生成，不是真实手机号。
- API 支持可配置 Bearer 鉴权；本地运行建议绑定 `127.0.0.1`，未作为生产部署方案。
- 当前尚未完成独立标注集验证、并发压测、线上监控和灾难恢复演练。

## 上游项目与许可证

本项目基于 Joshua Carroll 的
[`JoshuaC215/agent-service-toolkit`](https://github.com/JoshuaC215/agent-service-toolkit)
进行业务化二次开发。原项目及本项目继续遵循仓库中的 MIT License，并保留原版权声明。
