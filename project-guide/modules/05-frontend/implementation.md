# 05 前端与客户端：实现文档

> 涉及文件：`src/client/client.py`、`src/streamlit_app.py`、`src/mysql_browser.py`、
> `src/schema/task_data.py`、`src/voice/`（上游的语音功能，本项目默认不启用）
>
> 原理部分见 [principles.md](principles.md)。

## 1. 组成

| 组件 | 端口 | 作用 |
| --- | --- | --- |
| `streamlit_app.py` | 8501 | 聊天界面（上游模板，本项目改了标题和欢迎语，并修复了 HITL 渲染） |
| `mysql_browser.py` | 8081 | 只读 MySQL 浏览器（本项目新增，只在 Docker 中运行） |
| `client/AgentClient` | — | 封装后端 HTTP 和 SSE 调用，被 Streamlit 使用 |

两个前端都**只通过 HTTP 访问后端**，不直接连接数据库或模型。

## 2. `AgentClient`（`client/client.py`）

| 方法 | 对应接口 | 说明 |
| --- | --- | --- |
| `__init__(base_url, agent, timeout, get_info=True)` | `GET /info` | 读取 Agent 列表；`AUTH_SECRET` 从环境变量读取 |
| `update_agent(agent)` | — | 切换 Agent，并校验它是否存在 |
| `invoke` / `ainvoke` | `POST /{agent}/invoke` | 返回 `ChatMessage` |
| `stream` / `astream` | `POST /{agent}/stream` | 生成器，逐个产出 `ChatMessage`（完整消息）或 `str`（Token） |
| `acreate_feedback` | `POST /feedback` | 提交评分 |
| `get_history(thread_id)` | `POST /history` | 读取历史 |

SSE 行解析（`_parse_stream_line`，第 177 行）：

```text
"data: [DONE]"               → None（结束）
{"type":"message", content}  → ChatMessage.model_validate(content)
{"type":"token",   content}  → str
{"type":"error",   content}  → ChatMessage(type="ai", content="Error: ...")
```

所有 HTTP 错误都被包装为 `AgentClientError`。

## 3. 聊天界面 `streamlit_app.py`

### 3.1 页面结构

```text
侧边栏
  ├─ 标题：电商智能客服与工单助手
  ├─ New Chat：生成新的 thread_id，清空消息
  ├─ Settings：选择模型 / 选择 Agent（默认 customer-support）/ 是否流式 / 是否语音
  ├─ Architecture / Privacy / Share/resume chat（上游功能）
主区域
  ├─ 欢迎语（customer-support 有专门的中文欢迎语）
  ├─ 历史消息
  └─ 输入框
```

### 3.2 会话标识

| 标识 | 来源 | 作用 |
| --- | --- | --- |
| `user_id` | session_state → URL 参数 → 新建 uuid（并写回 URL） | 跨会话标识用户 |
| `thread_id` | session_state → URL 参数（存在时调用 `get_history` 恢复）→ 新建 uuid | 对应后端的 Checkpoint 会话 |

“Share/resume chat”会生成带 `thread_id` 和 `user_id` 的 URL，打开这个 URL 就能恢复对话。

### 3.3 发送消息

```python
if use_streaming:
    stream = agent_client.astream(message, model, thread_id, user_id)
    await draw_messages(stream, is_new=True)
else:
    response = await agent_client.ainvoke(...)
st.rerun()
```

Streamlit 的执行模型是：**每次交互都从头到尾重新运行整个脚本**。消息列表必须保存在 `st.session_state` 中。

### 3.4 `draw_messages()`：渲染状态机（第 318 行）

同一个函数用于**回放历史消息**（`is_new=False`）和**渲染新的流式消息**（`is_new=True`）。

```mermaid
flowchart TD
    A[取下一条 msg<br/>优先使用 pending_msg] --> B{类型}
    B -- str（Token） --> T["追加到 streaming_content<br/>写入占位符（打字机效果）"]
    B -- human --> H[渲染用户气泡]
    B -- ai --> AI["content 非空：替换 Token 占位符<br/>有 tool_calls：为每个调用创建 st.status 折叠框"]
    AI --> TC{"下一条消息是 tool 吗?"}
    TC -- 是 --> R["在对应 tool_call_id 的折叠框中写 Output"]
    TC -- 否（HITL 中断） --> W["折叠框标记为 ⏸️ Waiting for approval<br/>这条消息存入 pending_msg，交回外层循环"]
    B -- tool --> TO["单独渲染为 🛠️ Tool result<br/>（HITL 恢复后，ToolMessage 前面没有 tool call）"]
    B -- custom --> CU["TaskData 进度展示（bg-task-agent 使用）"]
```

本项目修复的两处 HITL 渲染问题（代码注释中有说明）：

1. **`pending_msg` 机制**（第 352 行）：原逻辑认为 tool call 之后一定紧跟 ToolMessage，于是会把下一条消息
   当作工具结果“吞掉”。HITL 场景下，下一条其实是审批提示，必须放回外层循环正常渲染；
2. **`case "tool"` 分支**（第 469 行）：恢复执行后，流中可能只有 ToolMessage，前面没有对应的 AI tool call 消息，
   需要单独渲染，不能当作异常。

另外，“Share/resume chat”改用公开的 `st.context.url` 获取当前 URL，修复了 Streamlit 1.58 中访问私有属性导致的 `AttributeError`。

### 3.5 反馈

`handle_feedback()` 在最后一条消息下方显示 5 星评分，把评分归一化为 `(index+1)/5` 后提交到 `/feedback`，
用 `(run_id, 分数)` 去重。

## 4. 只读数据浏览器 `mysql_browser.py`

脚本式 Streamlit 页面，大约 80 行：

```text
api_get(path, params)   # httpx.GET，@st.cache_data(ttl=10) 缓存 10 秒
  ├─ /database/tables                   → 下拉框选择表（默认 olist_orders）
  ├─ olist_orders 时可以输入订单号（如 OL099422）精确查询
  ├─ 每页 20/50/100 行 + 页码
  └─ /database/tables/{table}?limit&offset&order_alias → pandas DataFrame 展示
```

工单表会提示“created_at 已从 UTC 转换为北京时间”。页面底部说明三类表：`olist_*`（真实数据和关联工单）、
`orders/customers`（3 笔演示订单）、`migration_history`（迁移记录）。

## 5. 与后端的部署关系

`docker/Dockerfile.app` 只安装 `client` 依赖组，只复制 `client/`、`schema/`、`voice/`、
`streamlit_app.py`、`mysql_browser.py`。前端容器里**没有 Agent、数据库驱动和 API Key**。
它通过环境变量 `AGENT_URL=http://agent_service:8080` 找到后端。

本地离线模式下，`start_demo.ps1` 用 `uv run streamlit run src/streamlit_app.py --server.port 8501` 启动聊天界面。
由于 `.env` 中有 `HOST=127.0.0.1`、`PORT=8080`，前端会拼出 `http://127.0.0.1:8080` 作为后端地址。
