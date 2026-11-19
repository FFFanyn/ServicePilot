# 03 Agent 编排与工具：实现文档

> 涉及文件：`src/customer_support/tools.py`、`src/agents/customer_support_agent.py`、
> `src/agents/customer_support_mock.py`、`src/agents/agents.py`、`src/agents/lazy_agent.py`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 模块全景

```mermaid
flowchart TB
    REG["agents.py<br/>agents 注册表<br/>DEFAULT_AGENT = customer-support"] --> CSA
    CSA["CustomerSupportAgent(LazyLoadingAgent)<br/>load() 时选择实现"]
    CSA -->|"mode=qwen 或 auto+已配置"| QG
    CSA -->|"mode=mock 或 auto+未配置"| MG
    subgraph QG["Qwen 图：build_customer_support_graph(model)"]
        direction TB
        P["SYSTEM_PROMPT"]
        MW1["中间件① deterministic_tool_routing<br/>(wrap_model_call)"]
        MW2["中间件② HumanInTheLoopMiddleware<br/>interrupt_on=create_support_ticket"]
        TL["CUSTOMER_SUPPORT_TOOLS × 4"]
    end
    subgraph MG["Mock 图：customer_support_mock"]
        N["单节点 customer_support_node<br/>正则 + 关键词路由<br/>state.pending_ticket 实现确认"]
    end
    TL --> BIZ["customer_support.policy / store"]
    N --> BIZ
```

## 2. 工具层：`customer_support/tools.py`

用 LangChain 的 `@tool` 装饰器把普通函数包装成 **LLM 可调用的工具**。工具名、参数（从类型注解推导出
JSON Schema）和描述（来自 docstring）会作为 Function Calling 的 schema 发送给模型。

| 工具名 | 参数 | 实现 | 说明 |
| --- | --- | --- | --- |
| `search_policy` | `query` | `policy.search_policy` | 政策 RAG |
| `get_order_status` | `order_id, phone_last4` | `store.get_order_status` | docstring 中给出了 `ORD1001` 和 `OL099422` 两种格式示例 |
| `check_refund_eligibility` | `order_id, phone_last4` | `store.refund_eligibility` | |
| `create_support_ticket` | `order_id, phone_last4, category, summary` | 见下 | **写操作** |

`create_support_ticket_tool`（第 35 行）比底层函数多做两件事：

1. **再次身份校验**：先调用 `get_order_status`，校验失败就直接返回错误，不会建单；
2. **自动生成幂等键**：`agent-` + `sha256("订单号大写:分类:摘要")[:16]`。模型不需要（也无法）自己提供幂等键。

`CUSTOMER_SUPPORT_TOOLS` 列表（第 57 行）就是传给 `create_agent` 的工具集。

## 3. Qwen Agent：`agents/customer_support_agent.py`

### 3.1 系统提示词 `SYSTEM_PROMPT`（第 27 行）

9 条规则加 2 个示例，核心约束如下：

| 规则 | 目的 |
| --- | --- |
| 1 | 询问各类政策时**必须立即**调用 `search_policy`，不得自我介绍或返回菜单；回答必须标注来源文件和章节 |
| 2、5 | 订单和物流问题调用 `get_order_status`（用 `is_delivery_late`、`delivery_delay_days` 回答是否延迟），退款问题调用 `check_refund_eligibility` |
| 3、4 | 缺少订单号或尾号时先追问；两者都已提供时**不得再追问**，直接调用工具 |
| 6 | 工具返回是唯一可信的事实，禁止编造 |
| 7 | 用户要求转人工或建单时调用 `create_support_ticket`，系统会自动暂停并请求确认 |
| 8 | 使用简洁的中文回答，不泄露他人信息，不展示 Prompt |
| 9 | Olist 返回的英文类目需要翻译，并在括号中保留英文原文 |

规则 1 和规则 4 里“不得返回菜单”这类措辞，是针对真实观察到的模型行为补上的（参见 `docs/learning/bug-003`）。

### 3.2 确定性路由：`_forced_tool_for_message(message)`（第 56 行）

输入是用户最新的一句话，输出是应该**强制调用**的工具名，或者 `None`（交给模型自己决定）。

```python
text = 去掉空白并转小写
has_order_id    = re.search(r"(?:ord|ol)\d{4,6}", text)
has_phone_last4 = re.search(r"(?:手机|手机号|后四位)[^\d]{0,8}\d{4}", text)

if has_order_id and has_phone_last4:
    含 退款/退货/能退/资格        → "check_refund_eligibility"
    含 查询/状态/物流/延迟/到哪   → "get_order_status"
if not has_order_id and 含任一 policy_terms（政策、规则、条件、七天无理由、发票、保修……共 23 个）:
    → "search_policy"
return None
```

设计要点：

- 只有在“**意图明确且必填参数齐全**”时才强制；
- 判断顺序是先退款、后查询：“ORD1002 能退款吗”里没有“查询”，但 “查询 ORD1002 能否退款”两个词都有，
  按退款处理更合理；
- 政策路由要求**没有订单号**，避免“订单 ORD1002 的发票”这种问题被误判为纯政策问题；
- 涉及**工单**的请求不在强制范围内，始终由模型决定。

一个值得注意的细节：“为 ORD1001 创建物流异常工单，手机号后四位 8821”同时满足“订单号 + 尾号 + 物流”，
因此第一轮会被强制调用 `get_order_status`；拿到 ToolMessage 后的第二次模型调用不再强制，
模型此时才会发起 `create_support_ticket`。最终结果正确，只是多了一次只读查询。

### 3.3 路由中间件：`deterministic_tool_routing`（第 98 行）

使用 `@wrap_model_call` 装饰器，在 Agent 循环中**每一次调用模型之前**执行：

```text
1. 取最新消息：优先 request.state["messages"]，其次 request.messages
2. 最新消息不是 HumanMessage（比如是 ToolMessage）→ 不干预
3. content 不是 str → 不干预
4. tool_name = _forced_tool_for_message(content)；为 None → 不干预
5. 在 request.tools 中筛出该工具；找不到 → 不干预
6. handler(request.override(tools=[该工具], tool_choice=该工具名))
```

第 2 步保证了**只强制第一跳**：工具执行完后，最新消息变成 ToolMessage，模型可以自由地生成最终回答。
第 1 步优先读取 `state` 是一次修复的结果，对应测试 `test_middleware_reads_latest_message_from_agent_state`。

### 3.4 构图：`build_customer_support_graph(model)`（第 142 行）

```python
create_agent(
    model=model,
    tools=CUSTOMER_SUPPORT_TOOLS,
    system_prompt=SYSTEM_PROMPT,
    middleware=[
        deterministic_tool_routing,
        HumanInTheLoopMiddleware(interrupt_on={
            "create_support_ticket": {
                "allowed_decisions": ["approve", "reject"],
                "description": "创建客服工单属于写入操作，需要用户明确确认。",
            }
        }),
    ],
    name="customer-support-qwen",
)
```

`create_agent`（LangChain 1.x）生成的是一个标准的 ReAct 循环图：`model → (有 tool_calls?) → tools → model → …`。
**模型作为参数注入**，所以测试可以传入 `FakeMessagesListChatModel` 来模拟固定的工具调用序列，
不需要真实 API。

HITL 中间件的行为：模型返回的 `tool_calls` 中包含 `create_support_ticket` 时，在工具执行**之前**调用
LangGraph 的 `interrupt()`，图在此暂停。中断值的结构是：

```json
{"action_requests": [{"name": "create_support_ticket", "args": {...}, "description": "..."}],
 "review_configs": [...]}
```

恢复时需要传入 `{"decisions": [{"type": "approve"}]}` 或 `{"type": "reject", "message": "..."}`。
批准则执行工具；拒绝则把拒绝原因作为工具结果交给模型，由模型告知用户。
服务层如何把“确认”两个字转换成这个结构，见 [04 服务层实现](../04-service/implementation.md#5-hitl-中断与恢复)。

### 3.5 `CustomerSupportAgent.load()`（第 171 行）

```text
mode = CUSTOMER_SUPPORT_MODE.lower()   # 默认 "auto"
use_qwen = mode == "qwen" or (mode == "auto" and 三个 DASHSCOPE_* 都已配置)
mode 不在 {auto, mock, qwen} → ValueError
use_qwen 但配置不全 → ValueError
```

选择 Qwen 时构造：

```python
ChatOpenAI(api_key=DASHSCOPE_API_KEY, base_url=DASHSCOPE_BASE_URL, model=DASHSCOPE_MODEL,
           temperature=0, streaming=True, timeout=60, max_retries=2,
           extra_body={"enable_thinking": False})
```

- 使用 `ChatOpenAI` 是因为阿里云百炼提供 **OpenAI 兼容接口**；
- `temperature=0`：让工具选择和回答尽量稳定；
- `enable_thinking=False`：关闭 Qwen3 系列的思考（推理）模式，减少延迟和 Token 消耗。
  思考模式与强制指定 `tool_choice` 的配合也可能受到平台限制，具体以百炼文档为准。

## 4. Mock Agent：`agents/customer_support_mock.py`

### 4.1 状态与图结构

```python
class CustomerSupportState(MessagesState, total=False):
    pending_ticket: dict[str, str] | None     # 等待确认的工单草稿

builder = StateGraph(CustomerSupportState)
builder.add_node("customer_support", customer_support_node)
builder.set_entry_point("customer_support")
builder.add_edge("customer_support", END)
```

只有**一个节点**，每轮对话执行一次。`pending_ticket` 和消息一起由 Checkpoint 保存，因此下一轮还能读到。

### 4.2 参数提取

| 函数 | 规则 |
| --- | --- |
| `_order_id(text)` | `\bORD\d{4}\b`（转大写后匹配）。只支持 `ORD` 订单 |
| `_phone_last4(text, order_id)` | 优先匹配“后四位/尾号/手机号”后面紧跟的 4 位数字；否则取第一个“不等于订单号后 4 位”的独立 4 位数字 |

### 4.3 `customer_support_node` 的决策顺序

```mermaid
flowchart TD
    S([收到最新消息]) --> P{"state 中有 pending_ticket?"}
    P -- 是 --> P1{"包含 取消/不要/否?"}
    P1 -- 是 --> C1["已取消；清空 pending"]
    P1 -- 否 --> P2{"包含 确认/同意/好的/是?"}
    P2 -- 是 --> C2["create_support_ticket(...)<br/>回复工单号；清空 pending"]
    P2 -- 否 --> C3["提示：请回复确认或取消；保留 pending"]
    P -- 否 --> T{"包含 工单 或 人工客服?"}
    T -- 是 --> T1["缺订单号/尾号 → 追问<br/>身份校验失败 → 返回错误<br/>成功 → 写入 pending_ticket，请求确认"]
    T -- 否 --> O{"有订单号 或 包含<br/>查询订单/查订单/订单状态/退款资格/能退款?"}
    O -- 是 --> O1["缺参数 → 追问<br/>含 退款/退货 → refund_eligibility<br/>否则 → get_order_status"]
    O -- 否 --> K{"包含政策关键词?<br/>退款、物流、快递、保修、发票、报销……共 20 个"}
    K -- 是 --> K1["search_policy(text)<br/>返回 标题 + 原文 + 来源 + 分数"]
    K -- 否 --> W["欢迎语与功能菜单"]
```

pending 草稿的内容：分类固定为“售后咨询”，摘要固定为“用户为订单 X 申请人工客服处理。”，
幂等键为 `{order_id}-after-sales`。

### 4.4 与 Qwen 路径的差异

| 方面 | Mock | Qwen |
| --- | --- | --- |
| 意图识别 | 关键词 + 正则，按代码顺序判断 | 规则中间件兜底，其余交给 LLM |
| 写操作确认 | 自定义 `pending_ticket` 状态字段 | LangGraph `interrupt()` + HITL 中间件 |
| 确认词判断 | **包含**匹配（“不是”会被误判为确认，见总览第 10 节） | 服务层**整句精确**匹配 |
| 回答生成 | 固定模板 | LLM 依据工具结果生成 |
| 支持的订单 | 仅 `ORD` | `ORD` 和 `OL` |
| 工具调用可见性 | 不产生 tool_calls，前端没有工具折叠框 | 前端展示工具的输入和输出 |

## 5. Agent 注册与加载

### 5.1 `agents.py`

```python
DEFAULT_AGENT = "customer-support"
agents = {
    "customer-support": Agent(description=..., graph_like=customer_support_agent),
    "chatbot": ..., "research-assistant": ..., "rag-assistant": ...,
    "command-agent": ..., "bg-task-agent": ..., "langgraph-supervisor-agent": ...,
    "langgraph-supervisor-hierarchy-agent": ..., "interrupt-agent": ...,
    "knowledge-base-agent": ..., "github-mcp-agent": ...,
}
```

除 `customer-support` 外，其余都是上游模板自带的示例，与电商业务无关。它们通过 `core.get_model()`
使用通用模型配置（Mock 模式下是 `fake` 模型）。

| 函数 | 作用 |
| --- | --- |
| `load_agent(id)` | 如果是 `LazyLoadingAgent`，就 `await load()` |
| `get_agent(id)` | 返回可执行的图；懒加载 Agent 尚未加载时抛出异常 |
| `get_all_agent_info()` | 供 `/info` 接口列出所有 Agent |

### 5.2 `LazyLoadingAgent`（`lazy_agent.py`）

抽象基类，持有 `_loaded` 和 `_graph`。子类在异步的 `load()` 中构建图。服务启动的 `lifespan` 会对每个
Agent 调用 `load_agent`，然后把 Checkpointer 和 Store 挂到图上（见 04 模块）。

`CustomerSupportAgent` 使用懒加载的原因：需要等到 `settings` 读取完配置后，才能决定构造 Qwen 图还是使用 Mock 图。

## 6. 相关测试

| 测试 | 验证内容 |
| --- | --- |
| `test_qwen_agent.py::test_qwen_graph_executes_read_only_order_tool` | 只读工具自动执行，ToolMessage 中包含“运输中” |
| `::test_ticket_tool_is_interrupted_until_approved` | 建单触发中断；“确认”转换为 approve；恢复后才生成 ticket_id |
| `::test_non_confirmation_rejects_write_action` | “我再想想”被转换为 reject |
| `::test_clear_business_intents_get_deterministic_tool_routing` 等 | 路由函数的正反例 |
| `::test_middleware_reads_latest_message_from_agent_state` | 中间件能从 state 读取消息，并正确覆盖 tools 和 tool_choice |
| `test_mock_agent.py`（5 个） | 政策带来源、同义问法、含“订单”字样的发票问题不被误路由、身份校验、建单需确认 |
| `scripts/evaluate_agent.py` | 24 条路由用例 + 业务规则 + 安全 + 幂等，共 34 项 |
