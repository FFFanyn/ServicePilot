# 项目总览：电商智能客服与工单协同 Agent

> 本文件夹是一套**阅读指南**，目标是让你在 1~2 小时内完整、准确地理解这个项目。
> 每个模块都有两份文档：
>
> - **实现文档（implementation.md）**：代码在哪、怎么组织、函数做了什么、数据怎么流动。
> - **原理文档（principles.md）**：背后用到的概念和理论，以及“为什么这样设计”。
>
> 所有结论都对照源码写成，文中给出了 `文件:行号` 方便跳转核对。

---

## 1. 一句话理解项目

用户在网页里用中文提问 → 后端的 LangGraph Agent 判断意图 → 调用 **4 个业务工具**
（政策检索 / 订单查询 / 退款资格 / 创建工单）→ 根据工具返回的“可信事实”组织回答；
其中**创建工单是写操作，必须先暂停并让用户回复“确认”**才会执行。

项目基于开源模板 [`JoshuaC215/agent-service-toolkit`](https://github.com/JoshuaC215/agent-service-toolkit)
二次开发：模板提供 FastAPI 服务、Streamlit 前端、Agent 注册表、Checkpoint 等通用骨架；
本项目新增的核心代码集中在 `src/customer_support/`、`src/agents/customer_support_*.py`、
`scripts/` 以及 `data/` 中的知识库和评测集。

## 2. 核心能力清单

| 能力 | 关键技术 | 代码入口 |
| --- | --- | --- |
| 政策问答（RAG） | Markdown 切片 + BGE 中文向量 + Chroma + 词法/向量混合检索 + 拒答阈值 | `src/customer_support/rag.py` |
| 订单查询 | 订单号 + 手机号后四位身份校验，统一失败响应 | `src/customer_support/store.py` |
| 退款资格判断 | 确定性规则（已签收、7 天内、未拆封），数据缺失时转人工审核 | `store.py` / `olist_store.py` / `mysql_store.py` |
| 工单创建 | Human-in-the-loop 确认 + 幂等键防重复 | `src/customer_support/tools.py` + `src/agents/customer_support_agent.py` |
| 两种 Agent | 在线 **Qwen Function Calling**；离线 **规则 Mock**（不需要 API Key） | `src/agents/customer_support_agent.py` / `customer_support_mock.py` |
| 服务化 | FastAPI + SSE 流式输出 + Bearer 鉴权 + 就绪检查 | `src/service/service.py` |
| 真实数据 | Olist 公开数据集 99,441 笔订单 → SQLite → MySQL（幂等迁移） | `scripts/import_olist.py` / `scripts/migrate_sqlite_to_mysql.py` |
| 评测 | 72 条 RAG 评测 + 34 条 Agent 确定性验收 + pytest | `scripts/evaluate_rag.py` / `scripts/evaluate_agent.py` |
| 部署 | Docker Compose 编排 5 个服务 | `compose.yaml` |

## 3. 系统架构

```mermaid
flowchart LR
    subgraph 前端["前端（Streamlit 进程）"]
        UI["streamlit_app.py<br/>聊天界面 :8501"]
        DBB["mysql_browser.py<br/>只读数据浏览 :8081"]
        CLI["client/AgentClient<br/>HTTP + SSE 客户端"]
        UI --> CLI
    end

    subgraph 后端["后端（FastAPI 进程 :8080）"]
        API["service.py<br/>/invoke /stream /history /ready"]
        REG["agents.py<br/>Agent 注册表"]
        CSA["CustomerSupportAgent<br/>（懒加载，选 Qwen 或 Mock）"]
        QWEN["Qwen 图<br/>create_agent + 中间件"]
        MOCK["Mock 图<br/>单节点规则路由"]
        TOOLS["customer_support/tools.py<br/>4 个工具"]
        RAG["rag.py<br/>PolicyKnowledgeBase"]
        STORE["store.py<br/>业务数据分发层"]
        CP["memory/<br/>Checkpoint（SQLite）"]
        API --> REG --> CSA
        CSA --> QWEN
        CSA --> MOCK
        QWEN --> TOOLS
        MOCK --> STORE
        MOCK --> RAG
        TOOLS --> RAG
        TOOLS --> STORE
        API -.保存/恢复对话状态.-> CP
    end

    CLI -->|POST /customer-support/stream| API
    DBB -->|GET /database/tables| API
    QWEN -->|OpenAI 兼容协议| LLM["阿里云百炼 Qwen"]
    RAG --> EMB["BGE-small-zh<br/>（fastembed/ONNX）"]
    RAG --> CHROMA[("Chroma<br/>data/chroma")]
    STORE --> SQLITE[("SQLite<br/>customer_support.db<br/>olist_support.db")]
    STORE --> MYSQL[("MySQL 8.4<br/>Docker 模式")]
```

### 分层视角

```text
表现层   streamlit_app.py / mysql_browser.py / client/
接口层   service/service.py  （HTTP、SSE、鉴权、HITL 恢复、事件挑选）
编排层   agents/customer_support_agent.py（Qwen）  agents/customer_support_mock.py（离线）
工具层   customer_support/tools.py  （LLM 能看到的 4 个函数）
领域层   customer_support/policy.py + rag.py（知识）  store.py / olist_store.py / mysql_store.py（业务数据）
存储层   Chroma 向量库、SQLite、MySQL、Checkpoint 数据库
```

## 4. 一次请求的完整生命周期

以“订单 ORD1002 能退款吗？手机号后四位 8821”为例（Qwen 模式）：

```mermaid
sequenceDiagram
    participant U as 用户/Streamlit
    participant C as AgentClient
    participant S as FastAPI service
    participant G as LangGraph(Qwen 图)
    participant M as deterministic_tool_routing 中间件
    participant L as Qwen
    participant T as check_refund_eligibility 工具
    participant D as store.py → SQLite/MySQL

    U->>C: 输入问题
    C->>S: POST /customer-support/stream (thread_id, message)
    S->>G: aget_state(thread_id) 检查是否有中断
    S->>G: astream({"messages":[HumanMessage]})
    G->>M: 调用模型前
    M->>M: 正则识别到订单号+手机号+“退款”
    M->>L: 只暴露 1 个工具 + tool_choice 强制调用
    L-->>G: AIMessage(tool_calls=[check_refund_eligibility])
    G->>T: 执行工具
    T->>D: get_order_status → 规则判断
    D-->>T: {eligible: true, reason: ...}
    T-->>G: ToolMessage(JSON)
    G->>M: 第二次调用模型（最新消息是 ToolMessage，不强制）
    M->>L: 正常调用
    L-->>G: 中文最终回答（流式 token）
    G-->>S: updates / messages 事件
    S-->>C: SSE: data: {"type":"token"...} / {"type":"message"...} / [DONE]
    C-->>U: 实时渲染文本和“工具调用”折叠框
```

创建工单时多了一个**中断—恢复**环节：

```text
第 1 轮：用户“为 ORD1001 创建工单…” → 模型产生 create_support_ticket 调用
        → HumanInTheLoopMiddleware 触发 interrupt，图暂停，状态写入 Checkpoint
        → 服务把中断格式化为“即将执行以下写操作…请回复确认”
第 2 轮：用户“确认” → 服务发现该 thread 有未完成中断
        → 转换为 Command(resume={"decisions":[{"type":"approve"}]})
        → 图从断点继续，真正执行工具写库 → 模型生成“工单已创建 TKT-xxxx”
```

## 5. 运行模式矩阵

项目通过环境变量组合出 4 种运行方式，理解它们能避免很多困惑：

| 维度 | 取值 | 由什么决定 | 说明 |
| --- | --- | --- | --- |
| Agent 实现 | `mock` / `qwen` / `auto` | `CUSTOMER_SUPPORT_MODE` | `auto`：DashScope 三项都配置时用 Qwen，否则 Mock（`customer_support_agent.py:171`） |
| 业务数据库 | `sqlite` / `mysql` | `BUSINESS_DATABASE_TYPE` | 只有 Docker 中设为 `mysql`（`store.py:21`） |
| 对话记忆（Checkpoint） | `sqlite` / `postgres` / `mongo` | `DATABASE_TYPE` | 本项目始终用 SQLite（`memory/__init__.py`） |
| 订单来源 | `ORDxxxx` / `OLxxxxxx` | 订单号格式 | `OL` + 6 位数字走 Olist 数据，否则走 3 笔演示订单（`olist_store.py:14`） |

> 注意：“业务数据库”和“Checkpoint 数据库”是**两套独立的存储**。前者存订单和工单，后者存
> LangGraph 的对话状态（包括被中断等待确认的那一步）。

典型组合：

| 场景 | Agent | 业务库 | 入口 |
| --- | --- | --- | --- |
| 新手离线演示 | Mock | SQLite | `scripts/setup_demo.cmd` + `start_demo.cmd` |
| 本地真实模型 | Qwen | SQLite | `.env` 填 DashScope 后 `start_demo.cmd` |
| 完整部署 | Qwen 或 Mock | MySQL | `scripts/start_docker.cmd`（`docker compose up`） |
| 单元测试 | 注入假模型 | 临时 SQLite | `pytest tests/customer_support` |

## 6. 目录地图（只列需要关心的部分）

```text
ecommerce-support-agent/
├── src/
│   ├── customer_support/        ★ 本项目核心领域代码
│   │   ├── policy.py            政策 Markdown 解析 + search_policy 对外入口
│   │   ├── rag.py               切片 / 向量化 / Chroma 索引 / 混合检索 / 拒答
│   │   ├── store.py             业务数据分发层 + 演示 SQLite（3 笔订单）
│   │   ├── olist_store.py       Olist SQLite 查询
│   │   ├── mysql_store.py       MySQL 实现 + 只读数据浏览
│   │   └── tools.py             暴露给 LLM 的 4 个 @tool
│   ├── agents/
│   │   ├── customer_support_agent.py  ★ Qwen 图、系统提示词、确定性路由中间件、HITL
│   │   ├── customer_support_mock.py   ★ 离线规则 Agent
│   │   ├── agents.py            Agent 注册表（默认 customer-support）
│   │   ├── lazy_agent.py        懒加载基类
│   │   └── 其余 *.py            上游模板自带的示例 Agent（chatbot、research 等）
│   ├── service/                 FastAPI 服务
│   ├── memory/                  Checkpoint / Store 初始化
│   ├── core/                    配置（settings）与通用模型工厂（llm）
│   ├── schema/                  请求/响应 Pydantic 模型
│   ├── client/                  Python HTTP 客户端
│   ├── streamlit_app.py         聊天前端
│   ├── mysql_browser.py         只读数据库浏览器
│   └── voice/                   上游自带语音功能（本项目未使用）
├── scripts/                     数据导入、迁移、评测、启动/验收脚本
├── data/
│   ├── policies/customer_service_policy.md   16 节政策知识库
│   └── evaluation/              评测集与结果报告
├── tests/customer_support/      ★ 本项目相关单元测试
├── docker/ + compose.yaml       容器化
└── docs/                        原有说明：部署、数据集、Bug 复盘
```

## 7. 模块文档索引

| # | 模块 | 涉及代码 | 实现 | 原理 |
| --- | --- | --- | --- | --- |
| 01 | 政策知识库 RAG | `policy.py`、`rag.py`、`data/policies/` | [实现](modules/01-rag/implementation.md) | [原理](modules/01-rag/principles.md) |
| 02 | 业务数据层 | `store.py`、`olist_store.py`、`mysql_store.py` | [实现](modules/02-business-data/implementation.md) | [原理](modules/02-business-data/principles.md) |
| 03 | Agent 编排与工具 | `tools.py`、`customer_support_agent.py`、`customer_support_mock.py`、`agents.py` | [实现](modules/03-agent/implementation.md) | [原理](modules/03-agent/principles.md) |
| 04 | 服务层与对话记忆 | `service/`、`memory/`、`core/`、`schema/` | [实现](modules/04-service/implementation.md) | [原理](modules/04-service/principles.md) |
| 05 | 前端与客户端 | `client/`、`streamlit_app.py`、`mysql_browser.py` | [实现](modules/05-frontend/implementation.md) | [原理](modules/05-frontend/principles.md) |
| 06 | 数据管道 | `scripts/import_olist.py`、`scripts/migrate_sqlite_to_mysql.py` | [实现](modules/06-data-pipeline/implementation.md) | [原理](modules/06-data-pipeline/principles.md) |
| 07 | 评测与测试 | `scripts/evaluate_*.py`、`scripts/demo_check.py`、`tests/` | [实现](modules/07-evaluation/implementation.md) | [原理](modules/07-evaluation/principles.md) |
| 08 | 部署与配置 | `compose.yaml`、`docker/`、`scripts/*.ps1`、`.env*.example` | [实现](modules/08-deployment/implementation.md) | [原理](modules/08-deployment/principles.md) |

## 8. 推荐阅读路线

**路线 A：30 分钟抓主干**

1. 本文第 3、4 节（架构 + 请求生命周期）
2. [03 Agent 实现](modules/03-agent/implementation.md)：看懂 4 个工具和两种 Agent
3. [01 RAG 实现](modules/01-rag/implementation.md)：看懂 `search()` 的打分融合
4. [04 服务层实现](modules/04-service/implementation.md) 中的“HITL 中断与恢复”一节

**路线 B：准备面试 / 深入原理**

按 01 → 03 → 04 → 02 → 06 → 07 → 08 → 05 的顺序读每个模块的 `principles.md`。
重点：RAG 的混合检索与拒答、Function Calling 与强制工具选择、Checkpoint 与 interrupt、
幂等性、身份校验的统一失败响应、评测指标的含义与局限。

**路线 C：动手调试**

1. 离线跑起来：`scripts/setup_demo.cmd` → `scripts/start_demo.cmd`（Windows）；
   Linux/WSL 下等价命令见 [08 部署实现](modules/08-deployment/implementation.md)。
2. 在 `rag.py` 的 `search()` 打断点，输入政策问题观察 `dense_relevance` / `lexical_score`。
3. 在 `service.py` 的 `_handle_input()` 打断点，观察“确认”如何变成 `Command(resume=...)`。

## 9. 关键设计决策速览

| 决策 | 理由 | 详见 |
| --- | --- | --- |
| 混合检索（向量 + 字符二元组）而非纯向量 | 纯向量对“七天无理由”这类专有短语不敏感，纯词法不懂同义改写；融合后 Hit@1 从 87.5% 提到 93.75% | 01 原理 |
| 设置相关度阈值拒答 | 宁可说“建议转人工”，也不拿无关政策硬答 | 01 原理 |
| 规则中间件强制工具选择 | 观察到 Qwen 在明确意图下仍会“自我介绍/返回菜单”，用确定性规则兜底；模糊意图仍交给模型 | 03 原理 |
| HITL 放在程序层（中间件）而非只靠 Prompt | Prompt 是软约束，中间件在工具执行前硬性中断 | 03、04 原理 |
| 幂等键 | 网络重试或用户重复确认时不重复建单 | 02 原理 |
| 身份校验失败与订单不存在返回完全相同的错误 | 防止通过错误信息差异枚举订单号 | 02 原理 |
| Olist 缺“是否拆封”字段时返回 `eligible: None` + 人工审核 | 不编造数据集中不存在的事实 | 02 原理 |
| 先 SQLite、后 MySQL，同一套接口 | 先在零依赖环境跑通业务和测试，再引入容器 | 02、06 原理 |
| Mock Agent 与 Qwen Agent 并存 | 无 Key 也能演示和测试；CI 不产生费用 | 03 原理 |

## 10. 阅读源码时发现的问题与局限

以下是对照代码核实过的现象，文档中不做美化，供你理解边界或作为后续改进点：

1. **Mock 的确认词存在误判**：`customer_support_mock.py:59` 用“包含”判断，确认词里有单字 `是`。
   用户回复“不是”时，先检查的取消词（取消/不要/否）都不匹配，于是被当成确认并创建工单。
   Qwen 路径在 `service.py:78` 使用**整句精确匹配**，没有这个问题。
2. **Mock 的订单号正则要求单词边界**：`customer_support_mock.py:30` 使用 `\bORD\d{4}\b`。
   “查询订单ORD1001”（中文后无空格）中“单”和“O”都属于 `\w`，没有边界，所以识别失败；
   带空格时正常。Mock 也只识别 `ORD`，不支持 `OL` 订单。
3. **`/database/*` 与 `/ready`、`/health` 不经过 Bearer 鉴权**：`service.py:506` 起这几个路由挂在 `app`
   上，而不是挂在带 `verify_bearer` 依赖的 `router` 上。本地 Compose 只绑定 `127.0.0.1`，
   风险有限，但公开部署时需要注意。另外 `/database/*` 不检查 `BUSINESS_DATABASE_TYPE`，
   在 SQLite 模式下调用会因连不上 MySQL 而报 500。
4. **每次检索都会调用 `ensure_index()`**：`rag.py:225` 每次查询都要重新读取政策文件、切片、计算 SHA-256，
   再调用一次 Chroma `get()`。评测报告中的延迟也包含这部分开销。
5. **SQLite 版建单没有并发冲突兜底**：MySQL 版捕获 `IntegrityError` 后会回查已有工单（`mysql_store.py:366`），
   SQLite 版没有（`store.py:236`）。两个并发请求可能让其中一个抛异常，不过不会建出两张单，
   因为 `UNIQUE` 约束仍然有效。
6. **Mock 的幂等键是 `{订单号}-after-sales`**：同一订单在 Mock 下永远只能有一张售后工单；
   Qwen 路径的幂等键由“订单号+分类+摘要”哈希生成，粒度更细。
7. **`/history` 固定读取默认 Agent**（上游遗留 TODO，`service.py:459`）。
8. 评测集由项目自己构造，指标只代表这套固定用例的结果（README 也作了同样声明）。
9. **HTTP 端到端验收在本机实测为 8/9，不是文档中写的 9/9**（2026-11-08，WSL2 / Linux，离线 Mock 模式）。
   失败的是 `demo_check.py` 第 2 项“商城对快递长时间不更新有什么处理规定？请标注来源。”，期望命中
   《物流时效与轨迹》，实际返回《换货与缺件补发》。原因是向量路把它排在第 6 名（相关度 0.573），而把
   《换货与缺件补发》排在第 1 名（0.631）；虽然词法路排第 1，但重合度只有 0.136，按 `min(1, 2×0.136)` 加权后
   分数不够。Mock 只展示第 1 条结果，所以答错了。对 ONNX 向量来说，不同平台或版本之间的微小数值差异就可能
   改变这种“险胜”情况下的排序。这个例子说明边界问题上的检索结果并不稳健。
   单元测试 `pytest tests/customer_support` 实测 26 passed。

## 11. 术语表

| 术语 | 含义 |
| --- | --- |
| RAG | 检索增强生成：先从知识库找到相关原文，再让模型或规则依据原文回答 |
| Embedding / 向量 | 把文本映射为定长浮点数组，语义相近的文本向量也相近（本项目 512 维） |
| Chroma | 本地向量数据库，负责存储向量并做近邻搜索 |
| BGE | 智源（BAAI）开源的文本向量模型，这里用 `bge-small-zh-v1.5` |
| Hit@k / MRR | 检索评测指标，见 07 原理 |
| Function Calling / Tool Calling | 模型输出结构化的“调用某函数、参数是什么”，由程序执行后把结果交回模型 |
| LangGraph | 把 Agent 表示为“状态 + 节点 + 边”的图执行框架，支持持久化与中断 |
| Checkpoint / Checkpointer | 每一步执行后的图状态快照，用 `thread_id` 区分会话 |
| HITL | Human-in-the-loop，人在回路：关键操作前暂停并等人批准 |
| interrupt / Command(resume) | LangGraph 的暂停与恢复机制 |
| SSE | Server-Sent Events，服务端向浏览器单向推送的流式 HTTP 协议 |
| 幂等 | 同一请求执行一次和执行多次效果相同 |
| Olist | 巴西电商公司公开的匿名订单数据集（CC BY-NC-SA 4.0） |
