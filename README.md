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

## 多意图客服

同一条消息可以同时咨询多个政策、查询不同订单，或按退款结果决定是否申请人工处理。
例如“订单 ORD1001 手机尾号 8821，物流到哪了？还能退吗？另外，发票怎么开？”
多订单请逐笔写明订单号和对应尾号。缺少凭据时，先处理其他问题，在同一会话下一轮补充即可。

- [任务计划](src/orchestration/task_schema.py)通过主题、连接词和多个订单号筛选复合请求。
  纯补参直接恢复待办，明确独立的政策问句可按规则拆分，其余交给模型。
  校验任务编号、循环依赖、条件来源和订单绑定后才执行。
- [分项回复](src/orchestration/fast_answers.py)直接展示可确定的订单状态、退款结论，
  并引用证据充分且仅有一条短引用的政策原文。其余问题才调用汇总模型。
  [结果生成评测](evaluation/multi_100_report.md)记录了前一版的优化效果。
- [多意图规划器](src/orchestration/planner.py)逐项区分公共规则与具体订单。
  对无上下文、各项均明确的独立只读请求直接规划，凭据只绑定到订单任务。
  条件、指代、写入或含糊请求交给模型。[100 条同集配对复测](evaluation/planner_100_report.md)
  同时报告全样本和剔除三对外部调用异常后的结果。
- [调度器](src/orchestration/scheduler.py)使用 LangGraph 工具节点分批并发，
  每批最多 4 个只读调用，每轮计划最多 5 项，最多包含 1 个工单。每批完成后检查后续依赖。
  未启用物流 MCP 时用订单工具查询物流。工单单独申请确认，确认或取消后汇总结果。
- 只读调用等待上限为 30 秒，超时不代表同步后台线程已经停止。规划和汇总分别限时 45 秒。
  多意图答复通过 SSE 完整消息返回，内部规划不逐字展示。单意图沿用原有调用流程。
- 规则筛选和模型拆分均可能漏识别。超过五项请拆分提问。条件支持前置成功、已签收、
  符合退款条件和不符合退款条件。规划校验失败时不会执行该计划。

离线回归测试使用模拟模型和工具，不需要外部模型服务。

```bash
.venv/bin/python -m pytest tests/customer_support/test_multi_intent.py -q
```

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

## 跨会话记忆与上下文压缩

客服页面侧栏的「跨会话记忆」默认关闭。点击「生成新密钥」，私下保存密钥，再点击
「启用或恢复记忆」。启用、切换或关闭记忆都会新建会话。如有待确认工单，请先完成确认或取消。

1. 发送「以后回答简洁一点」，再发送「我的耳机左耳没有声音，想换货」。
2. 点击「New Chat」，发送「继续上次的问题」。刷新页面或重启服务后，可输入原密钥恢复偏好和主题。
3. 发送「忘记我的偏好」仅移除回答偏好，发送「清除长期记忆」删除该密钥下的偏好和主题。
   关闭记忆不会删除数据。清除长期记忆不删除历史会话，验证清除效果请新建会话。

长期记忆使用独立的 `data/conversation_memory.sqlite3`，仅保存简洁或详细的回答偏好和
最近一次可识别的咨询标签。标签在 7 天后失效，下次访问该档案时清理。规则匹配可能遗漏细节，
无法恢复完整任务、历史授权或实时订单状态。密钥持有者可读取对应记忆，请勿分享或放进网址。
这是本地单机方案，未接入账号认证。

接口调用时在 `agent_config.memory_key` 传入由 `secrets.token_hex(32)` 生成的密钥。
换会话使用相同密钥和新的 `thread_id`。调用 `/history` 时将 `memory_key` 放在请求体顶层，
同时传入原始 `thread_id`。不传密钥时只使用普通会话。

上下文压缩对客服默认开启。每次模型调用保留最近最多 8 个用户轮次，消息预算约 4096 个
词元，不含系统提示和工具定义。更早轮次压缩为最多 5 个主题标签。当前轮次及其工具调用链
始终完整保留，单轮可能超过预算。压缩仅影响模型输入，检查点保留完整历史。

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
src/api/                 FastAPI、鉴权、流式响应与数据库路由
src/agents/              客服图、提示词和中间件
src/orchestration/       规划、依赖校验、调度、异常隔离和分项汇总
src/domain/              订单凭据、退款、工单和审批规则
src/tools/               客服工具定义与注册
src/rag/                 索引、检索、重排和证据判断
src/memory/              会话检查点、用户记忆和上下文
src/infrastructure/      数据库连接、仓储、Redis、MCP 和模型适配
src/observability/       路由与工具调用追踪
src/frontend/            Streamlit 客服和数据库浏览页面
src/customer_support/    原业务模块兼容入口
src/service/             原服务兼容入口
scripts/                 数据迁移、评测和部署验收脚本
tests/customer_support/  客服场景单元测试
evaluation/              固定评测集、基线、评测程序、指标与结果
data/policies/           示例政策知识库
docs/                    数据、部署和问题排查记录
```

服务入口为 `api.app:app`，原有 `service:app`、Streamlit 和脚本命令仍可使用。
新功能请在上表对应模块中实现。详见[模块边界与回归方法](docs/architecture-refactor.md)。

## 安全与边界

- `.env`、数据库、原始数据、模型缓存、Chroma 数据和本地日志均被 Git 忽略。
- Olist 数据为匿名公开数据；演示手机号后四位由匿名 ID 确定性生成，不是真实手机号。
- API 支持可配置 Bearer 鉴权；本地运行建议绑定 `127.0.0.1`，未作为生产部署方案。
- 当前尚未完成独立标注集验证、并发压测、线上监控和灾难恢复演练。

## 上游项目与许可证

本项目基于 Joshua Carroll 的
[`JoshuaC215/agent-service-toolkit`](https://github.com/JoshuaC215/agent-service-toolkit)
进行业务化二次开发。原项目及本项目继续遵循仓库中的 MIT License，并保留原版权声明。
