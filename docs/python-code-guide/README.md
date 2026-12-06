> 版本说明（2026-11-30）：本文保留历史实现与行号快照，部署与导入链已调整。当前使用本地 MySQL、scripts/init_mysql.py 与 CSV 直接导入；当前步骤见本地运行文档。

# Python 源码阅读指南

本指南按代码文件夹组织：**23 份目录文档，覆盖 95 个 Python 文件、466 个函数/方法和 64 个类**，另有本总索引。包含 `src/`、`scripts/`、`tests/`，包括私有函数、类方法、嵌套函数、测试夹具、包初始化文件和没有函数的启动脚本。

依据：2026-11-26 当前工作区源码。第三方虚拟环境、缓存和 Git 内部文件不属于项目代码范围。文档描述源码实际行为；没有执行模型请求、数据迁移或业务写入，也没有宣称测试已经通过。

## 如何使用

每份目录文档先介绍目录定位和文件职责，再按文件列出每个类与函数的源码位置、签名、中文职责、关键参数、分支与调用导航。函数签名中的返回注解描述返回结构，正文说明成功、失败或状态变更的具体含义。类的字段和枚举值保留源码摘录，便于对照。

源码链接采用相对路径，便于在仓库和 Markdown 阅读器中使用；`#L数字` 指向本次阅读快照的行号，源码变动后应重新核对。调用导航只辅助定位显式调用，不是完整静态调用图，框架调度由正文中的图和流程说明解释。

## 先理解当前实际架构

当前注册表只开放 `customer-support`，专用模型由 `ChatDeepSeek` 构造，固定使用源码中的 `deepseek-flash`，缺少密钥会报错。其他 Agent 文件是保留示例。旧的 `project-guide/` 有些描述仍涉及已不存在的 Mock/Qwen 入口；理解当前实现请以本指南及源码为准。

```mermaid
flowchart TD
    UI["聊天界面 streamlit_app.py"] --> CLI["AgentClient：HTTP 与 SSE"]
    CLI --> API["FastAPI：输入配置、历史与中断恢复"]
    API --> REG["注册表与延迟加载"]
    REG --> AG["DeepSeek 客服图"]
    AG --> ROUTE["确定性路由中间件"]
    ROUTE --> LLM["模型选择工具或组织答案"]
    LLM --> READ["政策 / 订单 / 退款资格"]
    LLM --> HITL["工单工具写前中断"]
    HITL --> CONFIRM["同一会话明确确认后恢复"]
    CONFIRM --> WRITE["身份校验与幂等建单"]
    READ --> RAG["BGE + Chroma + 词法融合"]
    READ --> DATA["业务统一数据层"]
    WRITE --> DATA
    DATA --> DB["演示 SQLite / Olist SQLite / MySQL"]
    API -. "会话检查点与长期 Store" .-> MEM["memory 模块"]
```

这张图是按当前文件整理的阅读地图。`confirmation.py` 的 `pending_actions` 模块目前独立存在，尚未被上述人工确认主链调用。

## 推荐阅读顺序

1. [客服领域](src/customer_support.md)：从四个工具看业务边界，再读政策、订单、退款和幂等。
2. [智能体编排](src/agents.md)：理解模型构造、规则路由、工具循环和工单中断。
3. [服务层](src/service.md)：理解普通调用、SSE、状态读取与 `Command(resume=...)`。
4. [客户端](src/client.md) 与 [界面入口](src.md)：理解用户输入与流式消息如何显示。
5. [配置](src/core.md)、[数据契约](src/schema.md)、[对话记忆](src/memory.md)：区分配置、协议与状态存储。
6. [数据与评测脚本](scripts.md)、[客服测试](tests/customer_support.md)：看数据如何生成，以及各条业务约束如何验证。
7. 最后按需阅读示例图和其余测试。

## 按文件夹查阅

| 代码文件夹 | 文档 | Python 文件数 | 函数/方法数 | 类数 |
| --- | --- | ---: | ---: | ---: |
| `scripts` | [详细说明](scripts.md) | 8 | 39 | 0 |
| `src` | [详细说明](src.md) | 5 | 12 | 0 |
| `src/agents` | [详细说明](src/agents.md) | 15 | 55 | 13 |
| `src/agents/bg_task_agent` | [详细说明](src/agents/bg_task_agent.md) | 2 | 8 | 2 |
| `src/agents/github_mcp_agent` | [详细说明](src/agents/github_mcp_agent.md) | 1 | 3 | 1 |
| `src/client` | [详细说明](src/client.md) | 2 | 11 | 2 |
| `src/core` | [详细说明](src/core.md) | 3 | 6 | 3 |
| `src/customer_support` | [详细说明](src/customer_support.md) | 8 | 50 | 3 |
| `src/memory` | [详细说明](src/memory.md) | 4 | 20 | 2 |
| `src/schema` | [详细说明](src/schema.md) | 4 | 6 | 24 |
| `src/service` | [详细说明](src/service.md) | 3 | 23 | 0 |
| `tests` | [详细说明](tests.md) | 1 | 4 | 0 |
| `tests/agents` | [详细说明](tests/agents.md) | 3 | 22 | 4 |
| `tests/app` | [详细说明](tests/app.md) | 2 | 21 | 0 |
| `tests/client` | [详细说明](tests/client.md) | 2 | 11 | 0 |
| `tests/core` | [详细说明](tests/core.md) | 2 | 26 | 0 |
| `tests/customer_support` | [详细说明](tests/customer_support.md) | 7 | 35 | 2 |
| `tests/integration` | [详细说明](tests/integration.md) | 1 | 2 | 0 |
| `tests/service` | [详细说明](tests/service.md) | 9 | 52 | 3 |

## 用两个请求把主链串起来

### 查询订单

1. 界面收集问题和会话标识，客户端发送 `/customer-support/invoke` 或 `/customer-support/stream`。
2. 服务读取会话图状态；没有中断时构造 `HumanMessage`。
3. 规则中间件若识别到订单、四位凭据和明确查询意图，就限制模型调用 `get_order_status`。
4. 工具交给统一数据层，选择 MySQL、Olist 或演示 SQLite，并校验凭据。
5. 工具结果回到图，模型据此组织中文答案；服务转换为统一消息或 SSE，再由界面显示。

### 创建工单

1. 模型请求 `create_support_ticket`，图中间件在执行前中断。
2. 服务把动作参数转成确认提示，检查点保留暂停位置。
3. 用户在同一 `thread_id` 回复“确认”；服务读取到中断并生成批准决策，其他非明确确认会生成拒绝。
4. 图恢复后才执行工具；工具再次校验订单和凭据，计算幂等键并调用数据层。
5. 数据层新建或复用工单，工具结果再交给模型回答。

## 最容易混淆的概念

| 概念 | 当前源码含义 |
| --- | --- |
| `BUSINESS_DATABASE_TYPE` | 控制订单、退款资格、工单的 SQLite/MySQL 后端 |
| `DATABASE_TYPE` | 控制图检查点后端，并影响长期 Store 的选择 |
| 检查点 | 会话状态与中断位置，依赖 `thread_id` |
| 长期 Store | 用户命名空间下的跨会话信息；SQLite/Mongo 模式当前回退内存 |
| `user_id` | 业务/记忆区分标识，URL 中的值不是登录凭证 |
| 退款资格 | 演示规则结论，不执行支付退款 |
| 幂等 | 相同幂等键复用工单，不等于人工确认或身份验证 |
| `eligible=None` | 缺失商品状态等关键事实，需要人工审核，不是布尔通过 |
| 政策 BGE/Chroma | `rag/retrieval.py`，本地中文政策管道 |
| 模板 OpenAI/Chroma | `agents/tools.py` 与 `scripts/create_chroma_db.py`，独立示例索引 |
| 通用 `model` 参数 | 服务协议保留的选择字段；客服专用模型仍由自身工厂固定构造 |
| 独立动作记录 | `confirmation.py` 的数据库状态，还没有接入当前图确认主流程 |

## 覆盖与核对说明

- 每个 Python 文件均在所属目录文档中有独立章节，包括 `__init__.py`。
- 每个通过词法分析识别的 `def`、`async def` 和 `class` 均有独立说明；嵌套函数使用完整限定名称区分。
- 测试说明覆盖验证目标、模拟依赖和重要断言含义；只有 `pass` 的占位测试已明确标识。
- 本次只新增阅读文档，未调整应用逻辑。已检查目录覆盖、定义覆盖、文件链接、行号及 Markdown 代码围栏；业务测试与外部服务验收未执行。

后续源码变动可能改变行号、工具配置与测试预期。本指南用于理解当前实现，运行行为始终以对应源码及实际验证为准。
