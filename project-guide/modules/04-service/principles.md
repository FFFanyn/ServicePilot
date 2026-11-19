# 04 服务层与对话记忆：原理文档

> 实现细节见 [implementation.md](implementation.md)。

## 1. 为什么要把 Agent 包装成 HTTP 服务

- **前后端解耦**：Streamlit、命令行、脚本、测试都可以通过同一套 HTTP 接口使用 Agent；
- **资源集中**：模型客户端、向量库、Embedding 模型、数据库连接在服务进程中只初始化一次；
- **凭据隔离**：API Key 只存在于服务端，前端容器根本不需要它（`Dockerfile.app` 甚至不会复制后端代码）；
- **可部署**：可以加健康检查、鉴权、日志和监控，按容器的方式运维。

## 2. LangGraph 的状态、Checkpoint 与 thread_id

### 2.1 图的状态

LangGraph 把 Agent 建模为**状态机**：状态是一个字典（这里主要是 `messages` 列表，Mock 还有
`pending_ticket`），每个节点读取状态并返回**增量更新**。`messages` 字段使用 `add_messages` 归约器，
返回的新消息会**追加**到列表，而不是覆盖整个列表。

### 2.2 Checkpoint

每执行完一个超步（super-step），Checkpointer 就把完整状态序列化并保存下来，键是
`(thread_id, checkpoint_id)`。这带来三种能力：

| 能力 | 说明 |
| --- | --- |
| **多轮对话** | 下一次请求带上同一个 `thread_id`，图会从上次的状态继续，模型能看到全部历史 |
| **中断与恢复** | `interrupt()` 抛出特殊信号，图停在当前节点，“下一步该执行什么”也被保存下来；之后可以用 `Command(resume=...)` 继续 |
| **故障恢复与回放** | 进程重启后，状态仍然在 SQLite 中 |

所以“确认”这一句话之所以能接上前文，本质上是**服务端按 thread_id 保存了状态**，而不是前端把历史发了回来。
HTTP 本身是无状态的，状态由 Checkpoint 承担。

### 2.3 为什么 Checkpoint 和业务库要分开

| | Checkpoint 库 | 业务库 |
| --- | --- | --- |
| 内容 | 对话消息、中断点等框架内部状态（序列化的二进制数据） | 订单、工单等领域数据 |
| 生命周期 | 随会话产生，可以清理 | 需要长期保存和审计 |
| 访问者 | 只有 LangGraph | 工具、报表、只读浏览器 |

混在一起会让业务库被框架的表结构污染，也不利于对两者分别扩展。本项目即使在 Docker 中使用 MySQL 作为业务库，
Checkpoint 仍然使用 SQLite。

## 3. Interrupt / Resume 的工作机制

```text
            第 1 次请求                                  第 2 次请求
 HumanMessage ─▶ model ─▶ [after_model: interrupt()] ║  Command(resume=决策)
                                │                    ║        │
                         保存 Checkpoint：             ║  加载 Checkpoint
                         tasks=[工具节点 + interrupts]  ║  中间件的 interrupt() 这次直接返回“决策”
                                │                    ║        │
                         返回审批提示                   ║  approve → 执行工具 → model → 回答
```

关键点：

- 恢复时，被中断的节点会**从头重新执行**，只是 `interrupt()` 不再暂停，而是直接返回 resume 值。
  因此 interrupt 之前的代码应当没有副作用。HITL 中间件在工具执行**之前**中断，满足这个要求；
- 服务层通过 `aget_state().tasks[*].interrupts` 判断是否存在挂起的中断，这是一个**纯读操作**；
- “用户回复什么”到“结构化决策”的映射放在服务层（`_hitl_resume_value`），图本身只处理结构化数据。
  换成按钮式前端时，图不需要任何修改。

## 4. 流式输出与 SSE

### 4.1 为什么要流式输出

LLM 生成一个完整回答可能需要几秒到十几秒。流式输出让用户在第一个 Token 生成时就能看到内容，
**首字延迟**（Time To First Token）远小于总延迟，体验差别很大。

### 4.2 SSE（Server-Sent Events）

```http
HTTP/1.1 200 OK
Content-Type: text/event-stream

data: {"type": "token", "content": "订单"}

data: {"type": "message", "content": {"type": "ai", "tool_calls": [...]}}

data: [DONE]
```

- 基于普通 HTTP 长响应，每条事件以 `data: ` 开头，以空行结束；
- 只支持**服务端到客户端**的单向推送，正好符合“请求一次、持续接收结果”的场景；
- 和 WebSocket 相比更简单：不需要协议升级，代理和负载均衡兼容性更好。

### 4.3 两类事件对应两种粒度

| 事件 | 来源 | 用途 |
| --- | --- | --- |
| `token` | `stream_mode="messages"`，即 LLM 逐 Token 的回调 | 实现打字机效果 |
| `message` | `stream_mode="updates"`，即节点完成后的状态增量 | 展示完整消息、工具调用、工具结果、审批提示 |

前端先用 token 拼出临时文本，等对应的完整 message 到达后再用它替换（见 05 模块）。

## 5. `/invoke` 的事件挑选：一个典型的集成陷阱

LangGraph 一次运行会产生多种事件，**顺序和数量取决于图的结构**：

```text
("updates", {"model": {...}})
("values",  {...完整状态...})
("updates", {"__interrupt__": (Interrupt(...),)})
("values",  {...})
```

如果简单地取最后一个事件，或者取最后一个 values，就会把审批提示漏掉。正确的语义是：

1. **中断优先**：只要本轮发生了中断，用户最需要看到的就是“请确认”；
2. **否则取最终状态**：最后一个 values 中的最后一条消息，才是 Agent 的最终回答。

这说明了一条集成经验：**不要依赖事件流的位置，要依赖事件的语义**。

## 6. 鉴权

Bearer Token 是最简单的共享密钥方案：客户端在请求头中带上 `Authorization: Bearer <AUTH_SECRET>`，
服务端比较字符串。

- 适合内部服务之间的调用，不适合区分多用户；
- 没有配置密钥时完全放行，并在启动时输出警告。“开发时方便、上线前必须配置”是常见取舍；
- 健康检查类接口通常不鉴权，方便编排系统探测。但本项目的 `/database/*` 也没有鉴权，属于需要注意的点
  （见总览第 10 节）。

更严格的做法是使用常量时间比较（`secrets.compare_digest`）防止时序攻击，并为每个用户签发 JWT。

## 7. 存活（health）与就绪（ready）

Kubernetes 和 Docker 都区分两种探针：

| 探针 | 回答的问题 | 本项目 |
| --- | --- | --- |
| Liveness / health | 进程还活着吗？ | `/health` 永远返回 ok（如果开启了 Langfuse，会附带其连接状态） |
| Readiness / ready | 能正常处理业务请求了吗？ | `/ready` 在 MySQL 模式下会真正查询一次订单表 |

在 Compose 中，`streamlit_app` 和 `db_browser` 的启动条件是 `agent_service: service_healthy`，
而健康状态来自 `/ready`。这样形成一条启动依赖链：**MySQL 就绪 → 数据迁移完成 → 服务能查询 → 前端启动**。

## 8. 生命周期（lifespan）与资源管理

FastAPI 的 `lifespan` 是一个异步上下文管理器：`yield` 之前是启动逻辑，之后是关闭逻辑。
用 `async with initialize_database() as saver` 包裹，可以保证服务关闭时数据库连接被正确释放。

“某个 Agent 加载失败只记录日志、不中断启动”是一种**故障隔离**：上游的示例 Agent（比如需要 GitHub Token 的
MCP Agent）没有配置时，不应拖累客服 Agent 的可用性。

## 9. 可观测性（可选）

- **LangSmith**：`/feedback` 把用户评分与 `run_id` 关联；
- **Langfuse**：开启 `LANGFUSE_TRACING` 后，会把 CallbackHandler 注入每次运行，记录每次模型调用、
  每次工具调用的输入输出和耗时。

`run_id` 使用 `uuid7`，它按时间有序，便于在追踪系统中排序。
