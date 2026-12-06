# src/service：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

FastAPI 接口层，负责鉴权、加载图、会话状态、中断恢复、消息转换和流式传输。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/service/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [service.py](../../../src/service/service.py) | FastAPI 应用主模块，包含生命周期、鉴权、图调用、中断恢复、SSE、反馈、历史、探针和只读数据库接口。 | 20 |
| [utils.py](../../../src/service/utils.py) | LangChain 消息到服务消息的适配，以及结构化内容的文本提取和工具内容过滤。 | 3 |

## 阅读时先掌握的关系

普通请求：路由 → get_agent → _handle_input → 图调用 → 消息转换。流式请求由 message_generator 把图事件转换为 SSE，每个事件格式为 data: JSON，加空行分隔，最后为 [DONE]。

updates 是节点状态更新，messages 是模型流片段，custom 是任意进度事件；并非三种相同来源。stream_tokens=False 仅过滤 token，仍保留完整 message。skip_stream 标签用于隐藏内部子模型 token，不会删除其检查点历史。

人工确认采用整句匹配；非明确确认都会形成拒绝，普通中断则原文恢复。服务当前仅读取首个中断任务的首个中断来恢复，没有完整的多中断选择协议。

router 上的 info/invoke/stream/feedback/history 受 verify_bearer 依赖控制；直接挂 app 的 health/ready/database 路由不经过该依赖。数据库浏览接口只连接 MySQL，SQLite 模式下不能据此认为浏览可用。

## __init__.py

源码：[src/service/__init__.py](../../../src/service/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = ["app"]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## service.py

源码：[src/service/service.py](../../../src/service/service.py)

FastAPI 应用主模块，包含生命周期、鉴权、图调用、中断恢复、SSE、反馈、历史、探针和只读数据库接口。

### _is_hitl_request（函数/方法）

位置：[service.py 第 48 行](../../../src/service/service.py#L48)。

```python
def _is_hitl_request(value: Any) -> bool:
```

检查对象是否是字典，且包含非空的 action_requests 列表，用于识别 LangChain 工具确认请求；并不深入验证每项内容。

**参数理解**：

- `value`：待检查、解析或格式化的值。

### _extract_ticket_interrupt（函数/方法）

位置：[service.py 第 56 行](../../../src/service/service.py#L56)。

```python
def _extract_ticket_interrupt(interrupt: Interrupt) -> dict[str, Any] | None:
```

只提取单个 create_support_ticket 中断的 ID、工具名和参数；非人工确认或其他工具返回 None，多动作、错误参数类型、缺少有效中断 ID 则抛 ValueError。目前是独立辅助函数，主调用链尚未调用它。

**参数理解**：

- `interrupt`：LangGraph 中断对象，含 value 与 id。

**关键调用导航**：`_is_hitl_request`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _format_interrupt（函数/方法）

位置：[service.py 第 85 行](../../../src/service/service.py#L85)。

```python
def _format_interrupt(value: Any) -> str:
```

将人工确认动作列表转为中文确认提示，逐项展示工具及 JSON 参数；普通中断直接 str 转换。只负责展示，不执行动作。

**参数理解**：

- `value`：待检查、解析或格式化的值。

**关键调用导航**：`_is_hitl_request`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _hitl_resume_value（函数/方法）

位置：[service.py 第 102 行](../../../src/service/service.py#L102)。

```python
def _hitl_resume_value(message: str, value: Any) -> Any:
```

普通中断直接返回用户文本；工具确认中断先去空白、转小写并裁掉末尾指定标点，仅当整句匹配确认/同意/批准/执行/好的/是时生成 approve，否则生成 reject。按动作数量生成 decisions，避免“不是”被当作确认。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `value`：待检查、解析或格式化的值。

**关键调用导航**：`_is_hitl_request`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### custom_generate_unique_id（函数/方法）

位置：[service.py 第 124 行](../../../src/service/service.py#L124)。

```python
def custom_generate_unique_id(route: APIRoute) -> str:
```

以路由函数名作为 OpenAPI 操作标识，方便生成客户端；显式设置 operation_id 的路由使用其自身设置。

**参数理解**：

- `route`：FastAPI 路由对象。

### verify_bearer（函数/方法）

位置：[service.py 第 129 行](../../../src/service/service.py#L129)。

```python
def verify_bearer( http_auth: Annotated[ HTTPAuthorizationCredentials | None, Depends(HTTPBearer(description="Please provide AUTH_SECRET api key.", auto_error=False)), ], ) -> None:
```

AUTH_SECRET 未配置时直接放行；已配置则要求请求凭据精确匹配，否则抛 HTTP 401。作为 router 公共依赖，不覆盖直接声明在 app 上的探针和数据库路由。

**参数理解**：

- `http_auth`：FastAPI 依赖解析出的 Bearer 凭据。

### lifespan（函数/方法）

位置：[service.py 第 143 行](../../../src/service/service.py#L143)。

```python
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
```

异步进入检查点和长期 Store 上下文，按需 setup，逐一加载注册智能体并注入 checkpointer/store，服务结束后退出资源上下文。加载异常会先记录，但之后 get_agent 仍可能报错，使整个启动失败，不能理解为保证跳过故障智能体。

**参数理解**：

- `app`：当前 FastAPI 应用实例。

**关键调用导航**：`initialize_database`、`initialize_store`、`saver.setup`、`store.setup`、`get_all_agent_info`、`load_agent`、`get_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### info（函数/方法）

位置：[service.py 第 190 行](../../../src/service/service.py#L190)。

```python
async def info() -> ServiceMetadata:
```

返回排序后的可选模型、注册智能体列表、默认智能体和默认模型，供客户端初始化和设置界面使用。

**关键调用导航**：`get_all_agent_info`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _handle_input（函数/方法）

位置：[service.py 第 201 行](../../../src/service/service.py#L201)。

```python
async def _handle_input(user_input: UserInput, agent: AgentGraph) -> tuple[dict[str, Any], UUID]:
```

生成运行 ID，并补齐会话与用户 ID；组装 RunnableConfig 和可选跟踪回调，拒绝 agent_config 覆盖 thread_id/user_id/model。读取图状态，有待恢复中断时构造 Command(resume=...)，否则构造 HumanMessage 输入；返回调用参数和运行 ID。

**参数理解**：

- `user_input`：校验后的服务请求模型。
- `agent`：智能体名称或客户端目标，具体类型见签名。

**关键调用导航**：`_hitl_resume_value`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### invoke（函数/方法）

位置：[service.py 第 261 行](../../../src/service/service.py#L261)。

```python
async def invoke(user_input: UserInput, agent_id: str = DEFAULT_AGENT) -> ChatMessage:
```

获取选定智能体并准备输入，执行图的 updates/values 输出；优先把中断转换成提示，否则从末尾 values 取最后一条消息，附运行 ID 后返回。执行阶段异常包装为 HTTP 500；图获取和输入处理发生在该 try 块之前。

**参数理解**：

- `user_input`：校验后的服务请求模型。
- `agent_id`：注册表中的智能体键。

**关键调用导航**：`get_agent`、`_handle_input`、`agent.ainvoke`、`langchain_to_chat_message`、`_format_interrupt`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### message_generator（函数/方法）

位置：[service.py 第 303 行](../../../src/service/service.py#L303)。

```python
async def message_generator( user_input: StreamInput, agent_id: str = DEFAULT_AGENT ) -> AsyncGenerator[str, None]:
```

订阅 updates/messages/custom 三种图流并兼容子图事件形状；处理中断、主管交接、消息字段元组和自定义消息，转换为 SSE message；过滤重复用户消息、skip_stream 节点与非 AI token，输出 token 事件。异常转为 error 事件，finally 发送 [DONE]。

**参数理解**：

- `user_input`：校验后的服务请求模型。
- `agent_id`：注册表中的智能体键。

**关键调用导航**：`get_agent`、`_handle_input`、`agent.astream`、`_format_interrupt`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _create_ai_message（函数/方法）

位置：[service.py 第 418 行](../../../src/service/service.py#L418)。

```python
def _create_ai_message(parts: dict) -> AIMessage:
```

通过 inspect.signature 获取 AIMessage 支持字段，过滤碎片字典中的额外键后实例化；缺少必需 content 仍由 Pydantic 报错，不会自动填补。

**参数理解**：

- `parts`：用于组装 AIMessage 的碎片字段字典。

### _sse_response_example（函数/方法）

位置：[service.py 第 425 行](../../../src/service/service.py#L425)。

```python
def _sse_response_example() -> dict[int | str, Any]:
```

构造 OpenAPI 的 text/event-stream 响应示例，展示 token 事件和结束标记；只描述接口，不负责实际推流。

### stream（函数/方法）

位置：[service.py 第 446 行](../../../src/service/service.py#L446)。

```python
async def stream(user_input: StreamInput, agent_id: str = DEFAULT_AGENT) -> StreamingResponse:
```

将 message_generator 包装为 text/event-stream 的 StreamingResponse；中间消息和逐 token 行为由生成器及 stream_tokens 控制。

**参数理解**：

- `user_input`：校验后的服务请求模型。
- `agent_id`：注册表中的智能体键。

**关键调用导航**：`message_generator`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### feedback（函数/方法）

位置：[service.py 第 464 行](../../../src/service/service.py#L464)。

```python
async def feedback(feedback: Feedback) -> FeedbackResponse:
```

接收运行 ID、评价键、分数和附加参数，调用 LangSmith 创建反馈并返回 success；它会写入外部跟踪系统。

**参数理解**：

- `feedback`：评价请求模型。

### history（函数/方法）

位置：[service.py 第 484 行](../../../src/service/service.py#L484)。

```python
async def history(input: ChatHistoryInput) -> ChatHistory:
```

固定读取 DEFAULT_AGENT 的指定 thread_id 检查点，将所有历史消息转换为服务 ChatMessage；失败返回 HTTP 500。未提供选择其他智能体的参数。

**参数理解**：

- `input`：历史查询请求模型。

**关键调用导航**：`get_agent`、`langchain_to_chat_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### health_check（函数/方法）

位置：[service.py 第 503 行](../../../src/service/service.py#L503)。

```python
async def health_check():
```

默认返回 status=ok；启用 Langfuse 时补充其认证连通状态，异常记日志并标为 disconnected。这不是业务数据库就绪检查。

### readiness_check（函数/方法）

位置：[service.py 第 520 行](../../../src/service/service.py#L520)。

```python
def readiness_check():
```

SQLite 模式直接返回 ready；MySQL 模式调用业务数据库健康检查，异常转 HTTP 503。SQLite 分支未实际读取数据库。

**关键调用导航**：`database_healthcheck`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### database_tables（函数/方法）

位置：[service.py 第 536 行](../../../src/service/service.py#L536)。

```python
def database_tables():
```

返回 MySQL 数据库表名，供本地只读学习页面使用；没有按 BUSINESS_DATABASE_TYPE 切换 SQLite。

**关键调用导航**：`list_database_tables`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### database_table_rows（函数/方法）

位置：[service.py 第 544 行](../../../src/service/service.py#L544)。

```python
def database_table_rows( table: str, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0), order_alias: str | None = None, ):
```

接收表名、受 FastAPI 范围约束的 limit/offset 和可选订单别名，调用只读分页查询；表名校验 ValueError 转 HTTP 404。

**参数理解**：

- `table`：待查询或迁移的表名。
- `limit`：最大记录数、候选数或可选导入订单数，按所在函数区分。
- `offset`：分页起始偏移。
- `order_alias`：可选 OL 订单别名过滤条件。

**关键调用导航**：`browse_database_table`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## utils.py

源码：[src/service/utils.py](../../../src/service/utils.py)

LangChain 消息到服务消息的适配，以及结构化内容的文本提取和工具内容过滤。

### convert_message_content_to_string（函数/方法）

位置：[utils.py 第 14 行](../../../src/service/utils.py#L14)。

```python
def convert_message_content_to_string(content: str | list[str | dict]) -> str:
```

字符串直接返回；列表内容仅拼接字符串及 type=text 的字典文本，过滤图像或其他结构块，使服务契约保持纯文本。

**参数理解**：

- `content`：待显示或转换的消息内容。

### langchain_to_chat_message（函数/方法）

位置：[utils.py 第 27 行](../../../src/service/utils.py#L27)。

```python
def langchain_to_chat_message(message: BaseMessage) -> ChatMessage:
```

按 HumanMessage、AIMessage、ToolMessage、通用 ChatMessage 分型转换；保留 AI 工具调用及响应元数据、工具回调 ID 和 custom 数据。遇到不支持的消息类型抛 ValueError。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。

**关键调用导航**：`convert_message_content_to_string`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### remove_tool_calls（函数/方法）

位置：[utils.py 第 67 行](../../../src/service/utils.py#L67)。

```python
def remove_tool_calls(content: str | list[str | dict]) -> str | list[str | dict]:
```

字符串原样返回；列表中移除 type=tool_use 的字典块，防止工具调用结构出现在普通 token 文本流。

**参数理解**：

- `content`：待显示或转换的消息内容。
