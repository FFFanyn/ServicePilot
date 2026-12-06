# src/agents：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

图编排层。当前注册表只开放 customer-support；其余文件是保留的框架示例，不能仅因文件存在就认为已通过服务暴露。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/agents/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [agents.py](../../../src/agents/agents.py) | 智能体注册表及统一加载、取图、发现接口；只注册 customer-support。 | 3 |
| [chatbot.py](../../../src/agents/chatbot.py) | 最小函数式聊天图示例，直接调用配置模型，不接入电商业务。 | 1 |
| [command_agent.py](../../../src/agents/command_agent.py) | 用 Command 在同一返回值里更新状态并选择下一节点的最小图示例。 | 3 |
| [customer_support_agent.py](../../../src/agents/customer_support_agent.py) | 当前真正注册使用的 DeepSeek 客服图，包含中文提示词、确定性工具路由和工单写前中断。直接运行时还执行模型连通测试。 | 6 |
| [interrupt_agent.py](../../../src/agents/interrupt_agent.py) | 生日提取示例：先读长期记忆，缺失时中断追问，得到生日后作答；用于理解图的暂停与恢复。 | 4 |
| [knowledge_base_agent.py](../../../src/agents/knowledge_base_agent.py) | AWS Bedrock Knowledge Bases 检索示例，采用检索→拼接上下文→模型回答的固定流水线。 | 6 |
| [langgraph_supervisor_agent.py](../../../src/agents/langgraph_supervisor_agent.py) | 数学与研究专家的主管图示例；模块顶层创建各 Agent 并编译图，搜索工具实际返回固定样本文本。 | 3 |
| [langgraph_supervisor_hierarchy_agent.py](../../../src/agents/langgraph_supervisor_hierarchy_agent.py) | 三级主管与专家委托图示例，保留完整交接历史以配合嵌套消息渲染。 | 1 |
| [lazy_agent.py](../../../src/agents/lazy_agent.py) | 延迟初始化抽象基类，规范异步加载与安全取图。 | 3 |
| [rag_assistant.py](../../../src/agents/rag_assistant.py) | 员工手册 RAG 模板：安全检查后让模型调用通用 Database_Search，再循环生成；不是电商政策 RAG 实现。 | 7 |
| [research_assistant.py](../../../src/agents/research_assistant.py) | 研究助手模板，使用网页搜索、计算器与可选天气工具，包含安全节点和工具循环。 | 7 |
| [safeguard.py](../../../src/agents/safeguard.py) | 模板中的提示注入分类器，定义分类模型、输入拼接和 JSON 输出解析；未配置 Groq 时跳过。 | 5 |
| [tools.py](../../../src/agents/tools.py) | 模板计算器及员工手册 Chroma 检索工具，使用 OpenAI 向量模型，与客服业务 tools 分开。 | 4 |
| [utils.py](../../../src/agents/utils.py) | 把字典包装成 LangChain 自定义消息并派发的公共结构。 | 2 |

## 阅读时先掌握的关系

当前主链：agents 注册表 → load_agent → CustomerSupportAgent.load → create_deepseek_graph → build_customer_support_graph。确定性路由只约束明确意图下的模型工具选择，不会在路由函数里直接执行数据库查询。

创建工单的执行顺序是：模型输出工具调用 → HumanInTheLoopMiddleware 中断 → 服务提示确认 → 同一会话提交确认 → Command 恢复 → create_support_ticket_tool 再校验身份 → 真正写库。提示词与程序拦截属于不同约束，真正阻止提前写库的是中间件。

其他图是保留示例。research_assistant 与 rag_assistant 都先做可选安全分类，再进入模型/工具循环；安全分类 ERROR 当前也被视作可继续分支。主管示例 web_search 返回固定字符串，不能当作实时搜索实现。

## __init__.py

源码：[src/agents/__init__.py](../../../src/agents/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = [
    "get_agent",
    "load_agent",
    "get_all_agent_info",
    "DEFAULT_AGENT",
    "AgentGraph",
    "AgentGraphLike",
]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## agents.py

源码：[src/agents/agents.py](../../../src/agents/agents.py)

智能体注册表及统一加载、取图、发现接口；只注册 customer-support。

### Agent（类）

位置：[agents.py 第 20 行](../../../src/agents/agents.py#L20)。

```python
class Agent:
```

注册项数据类，由文字描述和 graph_like 组成；graph_like 可为已编译图或需异步初始化的智能体对象。

**字段或枚举定义摘录**：

```python
    description: str
    graph_like: AgentGraphLike
```

### load_agent（函数/方法）

位置：[agents.py 第 33 行](../../../src/agents/agents.py#L33)。

```python
async def load_agent(agent_id: str) -> None:
```

按注册键取对象，只对 LazyLoadingAgent 异步调用 load；静态图无需初始化，未知键会抛 KeyError。

**参数理解**：

- `agent_id`：注册表中的智能体键。

**关键调用导航**：`graph_like.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_agent（函数/方法）

位置：[agents.py 第 40 行](../../../src/agents/agents.py#L40)。

```python
def get_agent(agent_id: str) -> AgentGraph:
```

按键取已编译图；若是延迟对象，先检查已加载再调用 get_graph。虽然原注释写着可加载，实际函数不会自动 await load，未加载会抛 RuntimeError。

**参数理解**：

- `agent_id`：注册表中的智能体键。

**关键调用导航**：`agent_graph.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_all_agent_info（函数/方法）

位置：[agents.py 第 54 行](../../../src/agents/agents.py#L54)。

```python
def get_all_agent_info() -> list[AgentInfo]:
```

把注册表中的键和描述转换为 AgentInfo 列表，用于 /info 和启动遍历；当前注册表仅包含 customer-support。

## chatbot.py

源码：[src/agents/chatbot.py](../../../src/agents/chatbot.py)

最小函数式聊天图示例，直接调用配置模型，不接入电商业务。

### chatbot（函数/方法）

位置：[chatbot.py 第 9 行](../../../src/agents/chatbot.py#L9)。

```python
async def chatbot( inputs: dict[str, list[BaseMessage]], *, previous: dict[str, list[BaseMessage]], config: RunnableConfig, ):
```

函数式图入口：取本次 inputs 中的 messages，若有 previous 则拼接此前保存的历史，再从配置选择模型并异步调用。通过 entrypoint.final 将 value 设为本轮 AI 响应，将 save 设为完整历史，区分“对外输出”和“下轮恢复的数据”；没有电商工具或业务规则。

**参数理解**：

- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`model.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## command_agent.py

源码：[src/agents/command_agent.py](../../../src/agents/command_agent.py)

用 Command 在同一返回值里更新状态并选择下一节点的最小图示例。

### AgentState（类）

位置：[command_agent.py 第 9 行](../../../src/agents/command_agent.py#L9)。

```python
class AgentState(MessagesState, total=False):
```

以 MessagesState 保存和合并消息的图状态类型。

### node_a（函数/方法）

位置：[command_agent.py 第 19 行](../../../src/agents/command_agent.py#L19)。

```python
def node_a(state: AgentState) -> Command[Literal["node_b", "node_c"]]:
```

随机选取分支，返回 Command 同时追加消息并指定下一节点 node_b 或 node_c，演示无需单独条件边也能动态路由。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

### node_b（函数/方法）

位置：[command_agent.py 第 38 行](../../../src/agents/command_agent.py#L38)。

```python
def node_b(state: AgentState):
```

返回固定的 Hello B 消息状态增量，作为分支 B 的终点示例。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

### node_c（函数/方法）

位置：[command_agent.py 第 43 行](../../../src/agents/command_agent.py#L43)。

```python
def node_c(state: AgentState):
```

返回固定的 Hello C 消息状态增量，作为分支 C 的终点示例。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

## customer_support_agent.py

源码：[src/agents/customer_support_agent.py](../../../src/agents/customer_support_agent.py)

当前真正注册使用的 DeepSeek 客服图，包含中文提示词、确定性工具路由和工单写前中断。直接运行时还执行模型连通测试。

### _build_deepseek_model（函数/方法）

位置：[customer_support_agent.py 第 33 行](../../../src/agents/customer_support_agent.py#L33)。

```python
def _build_deepseek_model() -> ChatDeepSeek:
```

检查 DEEPSEEK_API_KEY 后构造 ChatDeepSeek，模型固定为 deepseek-flash，温度为 0、启用流式、六十秒超时、最多两次重试，并通过 extra_body 禁用思考模式。客服运行和文件末尾连通性检查共用该函数，缺密钥直接报错。

### _forced_tool_for_message（函数/方法）

位置：[customer_support_agent.py 第 77 行](../../../src/agents/customer_support_agent.py#L77)。

```python
def _forced_tool_for_message(message: str) -> str | None:
```

去空白并转小写后识别订单号和四位手机号提示。有两项身份字段时，退款词优先路由退款资格，其次查询/物流词路由订单查询；没有订单号且命中政策关键词时路由政策检索。否则返回 None，保留模型自行判断。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。

**关键调用导航**：`re.search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### deterministic_tool_routing（函数/方法）

位置：[customer_support_agent.py 第 120 行](../../../src/agents/customer_support_agent.py#L120)。

```python
async def deterministic_tool_routing( request: ModelRequest, handler, ) -> ModelResponse:
```

模型调用中间件：优先从 request.state 取最新消息，回退 request.messages；仅对字符串 HumanMessage 尝试确定性路由。若目标工具实际存在，缩小可用工具并设置 tool_choice 强制选择；其他情况原样交给 handler。工具结果之后不会再次强制用户工具。

**参数理解**：

- `request`：模型调用上下文或 HTTP 请求构造对象。
- `handler`：中间件后续处理器，接收原请求或覆盖后的请求。

**关键调用导航**：`handler`、`_forced_tool_for_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### build_customer_support_graph（函数/方法）

位置：[customer_support_agent.py 第 163 行](../../../src/agents/customer_support_agent.py#L163)。

```python
def build_customer_support_graph(model: BaseChatModel) -> CompiledStateGraph:
```

用可注入模型、四个业务工具和中文系统提示创建工具调用图；依次接入确定性路由与 HumanInTheLoopMiddleware，后者只拦截 create_support_ticket，并只允许批准或拒绝。模型注入使测试可用假模型而不调用外部 API。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。

### create_deepseek_graph（函数/方法）

位置：[customer_support_agent.py 第 184 行](../../../src/agents/customer_support_agent.py#L184)。

```python
def create_deepseek_graph() -> CompiledStateGraph:
```

先构造专用 DeepSeek 模型，再创建客服图；是服务延迟加载和 LangGraph 开发入口可调用的工厂。

**关键调用导航**：`build_customer_support_graph`、`_build_deepseek_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### CustomerSupportAgent（类）

位置：[customer_support_agent.py 第 189 行](../../../src/agents/customer_support_agent.py#L189)。

```python
class CustomerSupportAgent(LazyLoadingAgent):
```

延迟加载的客服图包装器，继承通用加载状态与取图校验；当前不包含 Mock 或其他模型回退。

**本类方法**：`load`，逐项见后文。

### CustomerSupportAgent.load（函数/方法）

位置：[customer_support_agent.py 第 192 行](../../../src/agents/customer_support_agent.py#L192)。

```python
async def load(self) -> None:
```

构造客服图保存到 _graph，成功后设置 _loaded=True；构建失败会抛错，不能把未构建成功的对象当成已加载。

**关键调用导航**：`create_deepseek_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## interrupt_agent.py

源码：[src/agents/interrupt_agent.py](../../../src/agents/interrupt_agent.py)

生日提取示例：先读长期记忆，缺失时中断追问，得到生日后作答；用于理解图的暂停与恢复。

### AgentState（类）

位置：[interrupt_agent.py 第 21 行](../../../src/agents/interrupt_agent.py#L21)。

```python
class AgentState(MessagesState, total=False):
```

扩展消息状态，增加可能为空的 birthdate 字段，用于跨节点传递提取后的生日。

**字段或枚举定义摘录**：

```python
    birthdate: datetime | None
```

### wrap_model（函数/方法）

位置：[interrupt_agent.py 第 30 行](../../../src/agents/interrupt_agent.py#L30)。

```python
def wrap_model( model: BaseChatModel | Runnable[LanguageModelInput, Any], system_prompt: BaseMessage ) -> RunnableSerializable[AgentState, Any]:
```

将指定 system_prompt 加到状态历史前，再与模型组成可运行链；支持普通模型和结构化输出模型。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。
- `system_prompt`：放在历史消息前的系统消息。

### background（函数/方法）

位置：[interrupt_agent.py 第 47 行](../../../src/agents/interrupt_agent.py#L47)。

```python
async def background(state: AgentState, config: RunnableConfig) -> AgentState:
```

先调用模型输出一段星座背景说明，演示在 interrupt 之前已经完成的图工作。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### BirthdateExtraction（类）

位置：[interrupt_agent.py 第 68 行](../../../src/agents/interrupt_agent.py#L68)。

```python
class BirthdateExtraction(BaseModel):
```

结构化模型输出，包含可空的 YYYY-MM-DD 生日文本和提取理由。

**字段或枚举定义摘录**：

```python
    birthdate: str | None = Field(
        description="The extracted birthdate in YYYY-MM-DD format. If no birthdate is found, this should be None."
    )
    reasoning: str = Field(
        description="Explanation of how the birthdate was extracted or why no birthdate was found"
    )
```

### determine_birthdate（函数/方法）

位置：[interrupt_agent.py 第 77 行](../../../src/agents/interrupt_agent.py#L77)。

```python
async def determine_birthdate( state: AgentState, config: RunnableConfig, store: BaseStore ) -> AgentState:
```

优先用 user_id 命名空间从长期 Store 读取生日；未命中再调用结构化模型提取。生日缺失或解析失败则 interrupt 询问用户，恢复后把输入加入历史并递归提取；成功后尽力写入 Store，再返回 birthdate 状态。存储异常被记录而不终止提取。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。
- `store`：长期记忆 Store。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`、`determine_birthdate`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### generate_response（函数/方法）

位置：[interrupt_agent.py 第 190 行](../../../src/agents/interrupt_agent.py#L190)。

```python
async def generate_response(state: AgentState, config: RunnableConfig) -> AgentState:
```

结合已知生日和最近用户消息构造提示并调用模型作答；状态中没有生日则返回补充信息请求。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## knowledge_base_agent.py

源码：[src/agents/knowledge_base_agent.py](../../../src/agents/knowledge_base_agent.py)

AWS Bedrock Knowledge Bases 检索示例，采用检索→拼接上下文→模型回答的固定流水线。

### AgentState（类）

位置：[knowledge_base_agent.py 第 19 行](../../../src/agents/knowledge_base_agent.py#L19)。

```python
class AgentState(MessagesState, total=False):
```

保存消息、剩余步数、检索文档字典列表和拼好的知识上下文。

**字段或枚举定义摘录**：

```python
    remaining_steps: RemainingSteps
    retrieved_documents: list[dict[str, Any]]
    kb_documents: str
```

### get_kb_retriever（函数/方法）

位置：[knowledge_base_agent.py 第 28 行](../../../src/agents/knowledge_base_agent.py#L28)。

```python
def get_kb_retriever():
```

读取 AWS_KB_ID，缺失则报错；创建 Bedrock Knowledge Bases 检索器，每次召回三条。这条示例路径不使用电商本地 Chroma。

### wrap_model（函数/方法）

位置：[knowledge_base_agent.py 第 47 行](../../../src/agents/knowledge_base_agent.py#L47)。

```python
def wrap_model(model: BaseChatModel) -> RunnableSerializable[AgentState, AIMessage]:
```

构造随状态变化的系统提示预处理器，再串联模型；存在 kb_documents 时附加文档，否则明确说明无相关文档。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。

### wrap_model.create_system_message（函数/方法）

位置：[knowledge_base_agent.py 第 50 行](../../../src/agents/knowledge_base_agent.py#L50)。

```python
def create_system_message(state):
```

嵌套预处理函数：根据状态中的知识上下文生成系统消息，并在其后保留原对话历史，要求回答依据文档并标注来源。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

### retrieve_documents（函数/方法）

位置：[knowledge_base_agent.py 第 85 行](../../../src/agents/knowledge_base_agent.py#L85)。

```python
async def retrieve_documents(state: AgentState, config: RunnableConfig) -> AgentState:
```

选取最近一条 HumanMessage 为查询，异步检索并抽取 id、来源、标题、正文及相关分数；没有用户消息或检索失败时返回空检索结果，异常写日志。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_kb_retriever`、`retriever.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### prepare_augmented_prompt（函数/方法）

位置：[knowledge_base_agent.py 第 124 行](../../../src/agents/knowledge_base_agent.py#L124)。

```python
async def prepare_augmented_prompt(state: AgentState, config: RunnableConfig) -> AgentState:
```

把检索结果按序号、来源、标题和正文拼接进 kb_documents，作为下一节点的提示上下文；没有结果时不添加上下文。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

### acall_model（函数/方法）

位置：[knowledge_base_agent.py 第 147 行](../../../src/agents/knowledge_base_agent.py#L147)。

```python
async def acall_model(state: AgentState, config: RunnableConfig) -> AgentState:
```

从配置选择通用模型，调用带知识提示的模型链，将响应以消息增量返回。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## langgraph_supervisor_agent.py

源码：[src/agents/langgraph_supervisor_agent.py](../../../src/agents/langgraph_supervisor_agent.py)

数学与研究专家的主管图示例；模块顶层创建各 Agent 并编译图，搜索工具实际返回固定样本文本。

### add（函数/方法）

位置：[langgraph_supervisor_agent.py 第 11 行](../../../src/agents/langgraph_supervisor_agent.py#L11)。

```python
def add(a: float, b: float) -> float:
```

返回两个浮点数之和，供数学子智能体调用。

**参数理解**：

- `a`：第一个数值操作数。
- `b`：第二个数值操作数。

### multiply（函数/方法）

位置：[langgraph_supervisor_agent.py 第 16 行](../../../src/agents/langgraph_supervisor_agent.py#L16)。

```python
def multiply(a: float, b: float) -> float:
```

返回两个浮点数之积，供数学子智能体调用。

**参数理解**：

- `a`：第一个数值操作数。
- `b`：第二个数值操作数。

### web_search（函数/方法）

位置：[langgraph_supervisor_agent.py 第 21 行](../../../src/agents/langgraph_supervisor_agent.py#L21)。

```python
def web_search(query: str) -> str:
```

示例搜索工具，返回硬编码的公司员工数信息，并没有真正执行网络检索。

**参数理解**：

- `query`：待检索的问题文本。

## langgraph_supervisor_hierarchy_agent.py

源码：[src/agents/langgraph_supervisor_hierarchy_agent.py](../../../src/agents/langgraph_supervisor_hierarchy_agent.py)

三级主管与专家委托图示例，保留完整交接历史以配合嵌套消息渲染。

### workflow（函数/方法）

位置：[langgraph_supervisor_hierarchy_agent.py 第 10 行](../../../src/agents/langgraph_supervisor_hierarchy_agent.py#L10)。

```python
def workflow(chosen_model):
```

使用传入模型构造数学专家、研究主管和顶层主管的三级图；内部智能体加 skip_stream 标签过滤中间 token，保留完整历史与交接消息，返回待编译的顶层主管图。

**参数理解**：

- `chosen_model`：构建主管及子智能体时共用的模型。

## lazy_agent.py

源码：[src/agents/lazy_agent.py](../../../src/agents/lazy_agent.py)

延迟初始化抽象基类，规范异步加载与安全取图。

### LazyLoadingAgent（类）

位置：[lazy_agent.py 第 9 行](../../../src/agents/lazy_agent.py#L9)。

```python
class LazyLoadingAgent(ABC):
```

定义需要异步初始化的智能体公共接口，将对象创建与图构建分开。

**本类方法**：`__init__`、`load`、`get_graph`，逐项见后文。

### LazyLoadingAgent.__init__（函数/方法）

位置：[lazy_agent.py 第 12 行](../../../src/agents/lazy_agent.py#L12)。

```python
def __init__(self) -> None:
```

将加载标记设为 False、图引用设为 None，建立可检测的初始状态。

### LazyLoadingAgent.load（函数/方法）

位置：[lazy_agent.py 第 18 行](../../../src/agents/lazy_agent.py#L18)。

```python
async def load(self) -> None:
```

抽象异步加载接口，要求子类完成资源初始化和图构建；基类实现直接抛 NotImplementedError。

### LazyLoadingAgent.get_graph（函数/方法）

位置：[lazy_agent.py 第 30 行](../../../src/agents/lazy_agent.py#L30)。

```python
def get_graph(self) -> CompiledStateGraph | Pregel:
```

先检查 _loaded，再检查 _graph 是否存在，二者均满足才返回图；分别抛出明确的 RuntimeError，防止半初始化状态被使用。

## rag_assistant.py

源码：[src/agents/rag_assistant.py](../../../src/agents/rag_assistant.py)

员工手册 RAG 模板：安全检查后让模型调用通用 Database_Search，再循环生成；不是电商政策 RAG 实现。

### AgentState（类）

位置：[rag_assistant.py 第 20 行](../../../src/agents/rag_assistant.py#L20)。

```python
class AgentState(MessagesState, total=False):
```

在消息状态上增加安全分类结果和 RemainingSteps，用于安全分支与工具循环步数控制。

**字段或枚举定义摘录**：

```python
    safety: SafeguardOutput
    remaining_steps: RemainingSteps
```

### wrap_model（函数/方法）

位置：[rag_assistant.py 第 50 行](../../../src/agents/rag_assistant.py#L50)。

```python
def wrap_model(model: BaseChatModel) -> RunnableSerializable[AgentState, AIMessage]:
```

绑定本文件 tools，并用 RunnableLambda 在历史前添加系统提示，组成“状态转换→模型”的可运行链。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。

**关键调用导航**：`model.bind_tools`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### format_safety_message（函数/方法）

位置：[rag_assistant.py 第 59 行](../../../src/agents/rag_assistant.py#L59)。

```python
def format_safety_message(safety: SafeguardOutput) -> AIMessage:
```

将分类结果中的不安全类别拼成 AI 拒绝提示，供阻断分支返回。

**参数理解**：

- `safety`：结构化安全分类结果。

### acall_model（函数/方法）

位置：[rag_assistant.py 第 66 行](../../../src/agents/rag_assistant.py#L66)。

```python
async def acall_model(state: AgentState, config: RunnableConfig) -> AgentState:
```

读取配置模型并调用包装链；若剩余步数不足两步而模型仍请求工具，则返回步数不足说明，避免无法完成的工具循环；否则追加模型响应。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### safeguard_input（函数/方法）

位置：[rag_assistant.py 第 84 行](../../../src/agents/rag_assistant.py#L84)。

```python
async def safeguard_input(state: AgentState, config: RunnableConfig) -> AgentState:
```

调用 Safeguard 异步评估当前对话，把结果写入 safety；messages 返回空列表，不重复追加历史。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`safeguard.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### block_unsafe_content（函数/方法）

位置：[rag_assistant.py 第 90 行](../../../src/agents/rag_assistant.py#L90)。

```python
async def block_unsafe_content(state: AgentState, config: RunnableConfig) -> AgentState:
```

读取安全结果，生成阻断提示并追加到消息，图随后结束。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`format_safety_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### check_safety（函数/方法）

位置：[rag_assistant.py 第 105 行](../../../src/agents/rag_assistant.py#L105)。

```python
def check_safety(state: AgentState) -> Literal["unsafe", "safe"]:
```

把安全结果转换成条件边标签 unsafe 或 safe；只有 UNSAFE 被阻断，ERROR 在当前实现中也进入 safe 分支。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

### pending_tool_calls（函数/方法）

位置：[rag_assistant.py 第 126 行](../../../src/agents/rag_assistant.py#L126)。

```python
def pending_tool_calls(state: AgentState) -> Literal["tools", "done"]:
```

要求最新消息是 AIMessage；有 tool_calls 返回 tools 继续执行工具，否则返回 done 结束，类型不符时抛 TypeError。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

## research_assistant.py

源码：[src/agents/research_assistant.py](../../../src/agents/research_assistant.py)

研究助手模板，使用网页搜索、计算器与可选天气工具，包含安全节点和工具循环。

### AgentState（类）

位置：[research_assistant.py 第 18 行](../../../src/agents/research_assistant.py#L18)。

```python
class AgentState(MessagesState, total=False):
```

在消息状态上增加安全分类结果和 RemainingSteps，用于安全分支与工具循环步数控制。

**字段或枚举定义摘录**：

```python
    safety: SafeguardOutput
    remaining_steps: RemainingSteps
```

### wrap_model（函数/方法）

位置：[research_assistant.py 第 54 行](../../../src/agents/research_assistant.py#L54)。

```python
def wrap_model(model: BaseChatModel) -> RunnableSerializable[AgentState, AIMessage]:
```

绑定本文件 tools，并用 RunnableLambda 在历史前添加系统提示，组成“状态转换→模型”的可运行链。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。

**关键调用导航**：`model.bind_tools`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### format_safety_message（函数/方法）

位置：[research_assistant.py 第 63 行](../../../src/agents/research_assistant.py#L63)。

```python
def format_safety_message(safety: SafeguardOutput) -> AIMessage:
```

将分类结果中的不安全类别拼成 AI 拒绝提示，供阻断分支返回。

**参数理解**：

- `safety`：结构化安全分类结果。

### acall_model（函数/方法）

位置：[research_assistant.py 第 70 行](../../../src/agents/research_assistant.py#L70)。

```python
async def acall_model(state: AgentState, config: RunnableConfig) -> AgentState:
```

读取配置模型并调用包装链；若剩余步数不足两步而模型仍请求工具，则返回步数不足说明，避免无法完成的工具循环；否则追加模型响应。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### safeguard_input（函数/方法）

位置：[research_assistant.py 第 88 行](../../../src/agents/research_assistant.py#L88)。

```python
async def safeguard_input(state: AgentState, config: RunnableConfig) -> AgentState:
```

调用 Safeguard 异步评估当前对话，把结果写入 safety；messages 返回空列表，不重复追加历史。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`safeguard.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### block_unsafe_content（函数/方法）

位置：[research_assistant.py 第 94 行](../../../src/agents/research_assistant.py#L94)。

```python
async def block_unsafe_content(state: AgentState, config: RunnableConfig) -> AgentState:
```

读取安全结果，生成阻断提示并追加到消息，图随后结束。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`format_safety_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### check_safety（函数/方法）

位置：[research_assistant.py 第 109 行](../../../src/agents/research_assistant.py#L109)。

```python
def check_safety(state: AgentState) -> Literal["unsafe", "safe"]:
```

把安全结果转换成条件边标签 unsafe 或 safe；只有 UNSAFE 被阻断，ERROR 在当前实现中也进入 safe 分支。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

### pending_tool_calls（函数/方法）

位置：[research_assistant.py 第 130 行](../../../src/agents/research_assistant.py#L130)。

```python
def pending_tool_calls(state: AgentState) -> Literal["tools", "done"]:
```

要求最新消息是 AIMessage；有 tool_calls 返回 tools 继续执行工具，否则返回 done 结束，类型不符时抛 TypeError。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。

## safeguard.py

源码：[src/agents/safeguard.py](../../../src/agents/safeguard.py)

模板中的提示注入分类器，定义分类模型、输入拼接和 JSON 输出解析；未配置 Groq 时跳过。

### SafetyAssessment（类）

位置：[safeguard.py 第 12 行](../../../src/agents/safeguard.py#L12)。

```python
class SafetyAssessment(Enum):
```

安全评估枚举，区分 SAFE、UNSAFE、ERROR 三种状态。

**字段或枚举定义摘录**：

```python
    SAFE = "safe"
    UNSAFE = "unsafe"
    ERROR = "error"
```

### SafeguardOutput（类）

位置：[safeguard.py 第 18 行](../../../src/agents/safeguard.py#L18)。

```python
class SafeguardOutput(BaseModel):
```

结构化安全结果，包含评估枚举和不安全类别列表。

**字段或枚举定义摘录**：

```python
    safety_assessment: SafetyAssessment = Field(description="The safety assessment of the content.")
    unsafe_categories: list[str] = Field(
        description="If content is unsafe, the list of unsafe categories.", default=[]
    )
```

### parse_safeguard_output（函数/方法）

位置：[safeguard.py 第 68 行](../../../src/agents/safeguard.py#L68)。

```python
def parse_safeguard_output(output: str) -> SafeguardOutput:
```

优先提取响应中的 JSON 对象，依据 violation 的 1/0 转为 UNSAFE/SAFE；其他值或解析失败返回 ERROR，不把解析异常向外抛出。

**参数理解**：

- `output`：安全模型原始输出文本。

**关键调用导航**：`re.search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Safeguard（类）

位置：[safeguard.py 第 90 行](../../../src/agents/safeguard.py#L90)。

```python
class Safeguard:
```

可选的提示注入识别器；使用 Groq 安全模型，也支持未配置时直接放行。

**本类方法**：`__init__`、`_compile_messages`、`invoke`、`ainvoke`，逐项见后文。

### Safeguard.__init__（函数/方法）

位置：[safeguard.py 第 91 行](../../../src/agents/safeguard.py#L91)。

```python
def __init__(self) -> None:
```

没有 GROQ_API_KEY 时将 model 设为空并跳过检查；有密钥时加载专用安全模型，附加 skip_stream 标签并保存系统政策提示。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Safeguard._compile_messages（函数/方法）

位置：[safeguard.py 第 101 行](../../../src/agents/safeguard.py#L101)。

```python
def _compile_messages(self, messages: list[AnyMessage]) -> list[AnyMessage]:
```

只保留 AI 和用户消息，分别标记 Agent/User，拼成待分类文本，再与安全系统提示组成模型输入。

**参数理解**：

- `messages`：对话消息列表。

### Safeguard.invoke（函数/方法）

位置：[safeguard.py 第 111 行](../../../src/agents/safeguard.py#L111)。

```python
def invoke(self, messages: list[AnyMessage]) -> SafeguardOutput:
```

同步安全分类；模型未启用时返回 SAFE，否则调用模型并解析文本结果。

**参数理解**：

- `messages`：对话消息列表。

**关键调用导航**：`self._compile_messages`、`self.model.invoke`、`parse_safeguard_output`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Safeguard.ainvoke（函数/方法）

位置：[safeguard.py 第 118 行](../../../src/agents/safeguard.py#L118)。

```python
async def ainvoke(self, messages: list[AnyMessage]) -> SafeguardOutput:
```

异步安全分类入口，逻辑与同步版相同，使用 ainvoke 等待模型。

**参数理解**：

- `messages`：对话消息列表。

**关键调用导航**：`self._compile_messages`、`self.model.ainvoke`、`parse_safeguard_output`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## tools.py

源码：[src/agents/tools.py](../../../src/agents/tools.py)

模板计算器及员工手册 Chroma 检索工具，使用 OpenAI 向量模型，与客服业务 tools 分开。

### calculator_func（函数/方法）

位置：[tools.py 第 10 行](../../../src/agents/tools.py#L10)。

```python
def calculator_func(expression: str) -> str:
```

用 numexpr 计算数值表达式，局部仅显式提供 pi、e，清空全局字典；把结果转文本并去掉外层方括号，出错包装成 ValueError 供模型修正表达式。

**参数理解**：

- `expression`：numexpr 数值表达式。

**关键调用导航**：`numexpr.evaluate`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### format_contexts（函数/方法）

位置：[tools.py 第 46 行](../../../src/agents/tools.py#L46)。

```python
def format_contexts(docs):
```

将检索 Document 的 page_content 用双换行拼为一段上下文文本，不保留独立的元数据结构。

**参数理解**：

- `docs`：检索得到的 Document 列表。

### load_chroma_db（函数/方法）

位置：[tools.py 第 50 行](../../../src/agents/tools.py#L50)。

```python
def load_chroma_db():
```

构造 OpenAIEmbeddings，打开 ./chroma_db 的模板向量库并返回 k=5 的检索器；向量初始化失败时包装 RuntimeError。它与电商 BGE 政策库不是同一个索引。

### database_search_func（函数/方法）

位置：[tools.py 第 65 行](../../../src/agents/tools.py#L65)。

```python
def database_search_func(query: str) -> str:
```

取模板检索器，按问题同步召回文档，使用 format_contexts 拼为文本返回，作为 Database_Search 工具的底层函数。

**参数理解**：

- `query`：待检索的问题文本。

**关键调用导航**：`load_chroma_db`、`retriever.invoke`、`format_contexts`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## utils.py

源码：[src/agents/utils.py](../../../src/agents/utils.py)

把字典包装成 LangChain 自定义消息并派发的公共结构。

### CustomData（类）

位置：[utils.py 第 8 行](../../../src/agents/utils.py#L8)。

```python
class CustomData(BaseModel):
```

把任意字典数据包装为可在图中自定义流传输的 Pydantic 模型。

**字段或枚举定义摘录**：

```python
    "Custom data being sent by an agent"
    data: dict[str, Any] = Field(description="The custom data")
```

**本类方法**：`to_langchain`、`dispatch`，逐项见后文。

### CustomData.to_langchain（函数/方法）

位置：[utils.py 第 13 行](../../../src/agents/utils.py#L13)。

```python
def to_langchain(self) -> ChatMessage:
```

把 data 放入内容列表，生成 role=custom 的 LangChain ChatMessage。

### CustomData.dispatch（函数/方法）

位置：[utils.py 第 16 行](../../../src/agents/utils.py#L16)。

```python
def dispatch(self, writer: StreamWriter) -> None:
```

调用 StreamWriter 推送转换后的自定义消息，让服务 custom 流和前端任务状态可见。

**参数理解**：

- `writer`：LangGraph 自定义流写入器。

**关键调用导航**：`self.to_langchain`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
