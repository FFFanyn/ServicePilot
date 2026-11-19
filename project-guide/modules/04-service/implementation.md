# 04 服务层与对话记忆：实现文档

> 涉及文件：`src/service/service.py`、`src/service/utils.py`、`src/memory/`、`src/core/settings.py`、
> `src/core/llm.py`、`src/schema/schema.py`、`src/run_service.py`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 启动流程

```mermaid
sequenceDiagram
    participant R as run_service.py
    participant U as uvicorn
    participant L as lifespan()
    participant M as memory/
    participant A as agents.py

    R->>R: load_dotenv()；logging.basicConfig(LOG_LEVEL)
    R->>R: Windows 下切换为 SelectorEventLoop
    R->>U: uvicorn.run("service:app", host, port, reload=MODE==dev)
    U->>L: 进入 lifespan
    L->>M: initialize_database() → AsyncSqliteSaver
    L->>M: initialize_store() → InMemoryStore
    L->>L: saver.setup() / store.setup()
    L->>L: 未配置 AUTH_SECRET 时输出 warning
    loop 每个注册的 Agent
        L->>A: load_agent(key)（失败只记录日志，不中断启动）
        L->>A: graph.checkpointer = saver；graph.store = store
    end
    L-->>U: yield（开始接收请求）
```

`settings` 在 `import core` 时就会实例化（`core/settings.py:264`），读取 `.env`。如果**一个 LLM Key 都没有**，
会直接抛出 `ValueError("At least one LLM API key must be provided.")`。所以 Mock 配置中有
`USE_FAKE_MODEL=true`：它让 `fake` 模型成为“已配置的提供方”，满足这项检查（DashScope 不在这个检查列表中）。

## 2. 配置：`core/settings.py`

基于 `pydantic-settings`，从环境变量和 `.env` 读取。和本项目相关的字段：

| 字段 | 默认值 | 作用 |
| --- | --- | --- |
| `HOST` / `PORT` | `0.0.0.0` / `8080` | 监听地址 |
| `AUTH_SECRET` | None | 设置后启用 Bearer 鉴权 |
| `LOG_LEVEL` | WARNING | 日志级别 |
| `DASHSCOPE_API_KEY` / `_BASE_URL` / `_MODEL` | None | Qwen 连接信息 |
| `CUSTOMER_SUPPORT_MODE` | `auto` | `auto` / `mock` / `qwen` |
| `DATABASE_TYPE` | `sqlite` | Checkpoint 后端 |
| `SQLITE_DB_PATH` | `checkpoints.db` | Checkpoint 文件位置 |
| `USE_FAKE_MODEL` | False | 启用 `fake` 模型 |
| `LANGFUSE_TRACING` / `LANGCHAIN_TRACING_V2` | False | 可观测性（可选） |

`model_post_init` 根据已配置的 Key 计算 `AVAILABLE_MODELS` 和 `DEFAULT_MODEL`，`/info` 接口会返回它们。

> `BUSINESS_DATABASE_TYPE`、`MYSQL_*`、`CUSTOMER_SUPPORT_DB_PATH`、`OLIST_DB_PATH` **不在 Settings 中**，
> 业务数据层通过 `os.getenv` 直接读取。

`core/llm.py` 的 `get_model()` 是上游的多厂商模型工厂（OpenAI、Anthropic、Groq、Ollama……），
只被示例 Agent 使用；客服 Agent 自己构造 `ChatOpenAI`。

## 3. 接口一览

| 方法 | 路径 | 鉴权 | 作用 |
| --- | --- | :---: | --- |
| GET | `/info` | ✓ | 返回 Agent 列表、可用模型、默认值 |
| POST | `/invoke`、`/{agent_id}/invoke` | ✓ | 同步调用，返回最后一条消息 |
| POST | `/stream`、`/{agent_id}/stream` | ✓ | SSE 流式返回中间消息和 Token |
| POST | `/feedback` | ✓ | 把评分写入 LangSmith |
| POST | `/history` | ✓ | 按 thread_id 读取历史（固定读取默认 Agent） |
| GET | `/health` | ✗ | 存活检查 |
| GET | `/ready` | ✗ | 就绪检查；MySQL 模式下会统计 `olist_orders` 行数 |
| GET | `/database/tables` | ✗ | 列出 MySQL 表（供只读浏览器使用） |
| GET | `/database/tables/{table}` | ✗ | 分页读取表数据（`limit` 1~100） |

鉴权的实现：`router = APIRouter(dependencies=[Depends(verify_bearer)])`，挂在 `router` 上的路由都需要鉴权；
`/health`、`/ready`、`/database/*` 直接挂在 `app` 上，因此**不需要鉴权**。`verify_bearer` 在没有配置
`AUTH_SECRET` 时直接放行。

请求体 `UserInput`（`schema/schema.py:40`）：

```json
{"message": "查询订单 ORD1001，手机号后四位 8821",
 "thread_id": "可选，不传则新建", "user_id": "可选",
 "model": "可选", "agent_config": {}}
```

`StreamInput` 在此基础上增加 `stream_tokens: bool = true`。

## 4. 请求处理核心：`_handle_input()`（`service.py:172`）

`/invoke` 和 `/stream` 共用这个函数，它负责构造 LangGraph 的输入：

```python
run_id    = uuid7()
thread_id = user_input.thread_id or uuid4()
config    = RunnableConfig(configurable={"thread_id", "user_id", ["model"], **agent_config},
                           run_id=run_id, callbacks=[Langfuse?])
# agent_config 中不能包含保留键 thread_id / user_id / model，否则返回 422

state = await agent.aget_state(config)                 # 读取该会话的 Checkpoint
interrupted = [t for t in state.tasks if t.interrupts]
if interrupted:                                        # 上一轮停在了中断点
    input = Command(resume=_hitl_resume_value(message, interrupts[0].value))
else:
    input = {"messages": [HumanMessage(message)]}
```

**同一个 HTTP 接口，自动判断这一轮是“新问题”还是“对审批的回复”**，客户端不需要区分。

## 5. HITL 中断与恢复

三个辅助函数（`service.py:48~92`）：

| 函数 | 作用 |
| --- | --- |
| `_is_hitl_request(value)` | 判断中断值是否为 `HumanInTheLoopMiddleware` 的结构（包含非空的 `action_requests` 列表） |
| `_format_interrupt(value)` | 转换为面向用户的文本：`即将执行以下写操作：- \`create_support_ticket\`：{参数 JSON} 请回复“确认”执行，或回复“取消”。` |
| `_hitl_resume_value(message, value)` | 用户回复去掉首尾空白、转小写并去掉末尾的 `。！!` 后，**整句**属于 {确认, 同意, 批准, 执行, 好的, 是} 时，每个 action 都转换为 `approve`；否则都转换为 `reject`（附带“用户未明确确认或已取消，本次写操作未执行。”） |

不是 HITL 结构的中断（例如上游 interrupt-agent 的中断）会原样把文本作为 resume 值传回。

完整的两轮交互：

```text
第 1 轮  message="为 ORD1001 创建人工客服工单，手机号后四位 8821"
         → 新输入 → 模型发起 create_support_ticket → 中间件 interrupt
         → Checkpoint 记录 tasks[...].interrupts
         → 服务返回 _format_interrupt(...) 生成的确认提示

第 2 轮  message="确认"（同一个 thread_id）
         → aget_state 发现中断 → Command(resume={"decisions":[{"type":"approve"}]})
         → 图从中断点继续 → 执行工具写库 → ToolMessage → 模型生成回答
```

## 6. `/invoke`：从事件中挑选最终结果（`service.py:230`）

```python
events = await agent.ainvoke(**kwargs, stream_mode=["updates", "values"])
# events 是 [(mode, payload), ...] 列表

1. 正序扫描：只要有 updates 事件包含 "__interrupt__" → 返回格式化后的审批提示（优先级最高）
2. 否则倒序扫描：找到最后一个 values 事件 → 返回其 messages[-1]
3. 两者都没有 → 抛出异常 → 500
```

这段逻辑是 Bug 002 的修复成果：旧代码假设“最后一个事件一定是 values”，而且没有优先检查中断。
详见 `docs/learning/bug-002-qwen-agent-event-handling.md`。

## 7. `/stream`：SSE 事件生成（`message_generator`，`service.py:274`）

```python
async for event in agent.astream(**kwargs, stream_mode=["updates","messages","custom"], subgraphs=True):
```

`subgraphs=True` 时每个事件是三元组 `(namespace, mode, payload)`，否则是二元组。处理分支如下：

| mode | 处理 | 推送给客户端 |
| --- | --- | --- |
| `updates` | 遍历 `{节点名: 增量}`：`__interrupt__` 转为审批提示 AIMessage；其他节点取 `messages`；对 supervisor 类节点有特殊过滤（上游逻辑） | `{"type":"message","content":ChatMessage}` |
| `custom` | Agent 通过 `StreamWriter` 写出的自定义数据（bg-task-agent 使用） | `{"type":"message",...}`，type 为 custom |
| `messages` | LLM 的增量 Token（`AIMessageChunk`）；跳过带 `skip_stream` 标签的、非 AIMessageChunk 的、去掉 tool_use 后内容为空的 | `{"type":"token","content":"..."}` |

其他细节：

- 如果 updates 中出现 `(key, value)` 形式的元组片段，会先拼成 `AIMessage` 再转换（`_create_ai_message` 只保留 AIMessage 构造函数接受的字段）；
- 与本轮用户输入完全相同的 human 消息会被丢弃（LangGraph 会回显输入）；
- 每条消息都带上 `run_id`，便于前端反馈评分时关联；
- 出错时推送 `{"type":"error"}`，`finally` 中**一定**推送 `data: [DONE]`。

消息转换（`service/utils.py`）：`langchain_to_chat_message` 把 LangChain 的 Human、AI、Tool 消息以及
`role=custom` 的 ChatMessage 转换为项目统一的 `schema.ChatMessage`（type 为 human、ai、tool、custom 之一）。

## 8. 就绪检查与数据库浏览

```python
@app.get("/ready")
def readiness_check():
    if BUSINESS_DATABASE_TYPE != "mysql":  return {"status":"ready","business_database":"sqlite"}
    return mysql_store.database_healthcheck()   # 失败返回 503
```

Docker 中 `agent_service` 的 healthcheck 请求的就是 `/ready`。也就是说，**只有 MySQL 可查询时，
服务才会被判定为健康**，依赖它的 Streamlit 容器之后才会启动。

`/database/tables*` 直接调用 `mysql_store` 的只读函数，`ValueError`（非法或未知的表名）会转换为 404。

## 9. 对话记忆：`memory/`

| 组件 | 作用 | 本项目使用 |
| --- | --- | --- |
| Checkpointer（短期记忆） | 按 `thread_id` 保存每一步的图状态（消息、`pending_ticket`、中断点） | `AsyncSqliteSaver`，文件路径为 `SQLITE_DB_PATH` |
| Store（长期记忆） | 跨会话的键值存储 | SQLite 模式下是 `InMemoryStore`（重启即丢失），客服 Agent 没有使用 |

`initialize_database()` 根据 `DATABASE_TYPE` 返回 SQLite、Postgres 或 Mongo 的 saver 上下文管理器，
后两者是上游提供的可选项。

路径配置：

- 离线 Mock：`.env.mock.example` 设置为 `data/checkpoints.db`；
- Docker：`/app/runtime/checkpoints.db`，挂载命名卷 `agent_runtime`，容器重建后会话仍然保留。

## 10. 相关测试

`tests/service/` 下的测试来自上游模板：鉴权、流式输出、lifespan、message_generator、工具函数等。
与 HITL 相关的 `_format_interrupt` 和 `_hitl_resume_value` 在 `tests/customer_support/test_qwen_agent.py` 中测试。
