# src：Python 源码详解

[返回总索引](README.md)

## 本目录负责什么

应用入口与网页界面。负责启动后端、演示调用、渲染聊天和只读数据浏览。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [mysql_browser.py](../../src/mysql_browser.py) | 只读 Streamlit 数据浏览页，通过后端接口取表名、分页数据与可选订单过滤，自己不直接连接 MySQL。 | 1 |
| [run_agent.py](../../src/run_agent.py) | 直接调用图的模板演示，发送固定问题并打印结果；目前没有处理默认智能体的延迟初始化。 | 1 |
| [run_client.py](../../src/run_client.py) | 通过 Python 客户端演示同步/异步调用及混合消息流，需先启动服务。 | 2 |
| [run_service.py](../../src/run_service.py) | FastAPI 启动入口。顶层加载配置与环境，直接运行时设置日志、Windows 事件循环策略和 Uvicorn 参数；没有自行定义函数。 | 0 |
| [streamlit_app.py](../../src/streamlit_app.py) | 聊天前端入口，组织会话、用户标识、设置、历史、消息流、工具结果、人工确认提示与评价。 | 8 |

## 阅读时先掌握的关系

运行入口需要区分：后端是 run_service.py，聊天页是 streamlit_app.py，只读浏览页是 mysql_browser.py。run_agent.py、run_client.py 保留模板演示，不代表生产请求入口。

streamlit_app.main 的主要顺序是：初始化客户端与用户标识 → 恢复会话 → 构建设置栏 → draw_messages 回放 → 接收输入 → 调用客户端 → 渲染结果。会话 thread_id 用于检查点，user_id 用于长期记忆命名空间；URL 参数均不构成认证。

当前客服图固定使用专用 DeepSeek 模型，界面和服务仍保留通用 model 字段，不能仅凭下拉框判断客服实际切换了模型。

## mysql_browser.py

源码：[src/mysql_browser.py](../../src/mysql_browser.py)

只读 Streamlit 数据浏览页，通过后端接口取表名、分页数据与可选订单过滤，自己不直接连接 MySQL。

### api_get（函数/方法）

位置：[mysql_browser.py 第 17 行](../../src/mysql_browser.py#L17)。

```python
def api_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
```

带十秒超时向 AGENT_URL 发起 GET、检查 HTTP 状态并返回 JSON；用 st.cache_data 缓存十秒，减少切换页面时的重复查询。页面表选择和分页逻辑在模块顶层执行。

**参数理解**：

- `path`：输入文件路径或接口路径，具体语义见函数职责。

## run_agent.py

源码：[src/run_agent.py](../../src/run_agent.py)

直接调用图的模板演示，发送固定问题并打印结果；目前没有处理默认智能体的延迟初始化。

### main（函数/方法）

位置：[run_agent.py 第 19 行](../../src/run_agent.py#L19)。

```python
async def main() -> None:
```

直接向已取得的默认图发送固定示例问题并打印最后响应；绕过 HTTP。当前模块在 main 前调用 get_agent，却没有先异步 load_agent，因此默认客服延迟图未加载时会提前失败，不能直接当作可用的客服启动方式。

**关键调用导航**：`agent.ainvoke`、`pretty_print`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## run_client.py

源码：[src/run_client.py](../../src/run_client.py)

通过 Python 客户端演示同步/异步调用及混合消息流，需先启动服务。

### amain（函数/方法）

位置：[run_client.py 第 8 行](../../src/run_client.py#L8)。

```python
async def amain() -> None:
```

演示异步客户端：读取服务元数据、非流式调用、再消费 token 与 ChatMessage 混合异步流并打印。示例问题和模型名沿用模板。

**关键调用导航**：`client.ainvoke`、`response.pretty_print`、`client.astream`、`message.pretty_print`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### main（函数/方法）

位置：[run_client.py 第 30 行](../../src/run_client.py#L30)。

```python
def main() -> None:
```

同步演示读取元数据、invoke 和 stream；直接运行文件时先执行此同步示例，再 asyncio.run 执行异步示例。

**关键调用导航**：`client.invoke`、`response.pretty_print`、`client.stream`、`message.pretty_print`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## run_service.py

源码：[src/run_service.py](../../src/run_service.py)

FastAPI 启动入口。顶层加载配置与环境，直接运行时设置日志、Windows 事件循环策略和 Uvicorn 参数；没有自行定义函数。

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

**顶层执行顺序**：初始化日志 → Windows 下切换 Selector 事件循环策略 → `uvicorn.run("service:app", ...)`。`MODE=dev` 控制热重载，`GRACEFUL_SHUTDOWN_TIMEOUT` 控制优雅退出等待。

## streamlit_app.py

源码：[src/streamlit_app.py](../../src/streamlit_app.py)

聊天前端入口，组织会话、用户标识、设置、历史、消息流、工具结果、人工确认提示与评价。

### get_or_create_user_id（函数/方法）

位置：[streamlit_app.py 第 32 行](../../src/streamlit_app.py#L32)。

```python
def get_or_create_user_id() -> str:
```

按 session_state、URL 查询参数、新生成 UUID 的顺序取得用户标识，并同步到会话与 URL。USER_ID_COOKIE 只是变量名，这里没有写入浏览器 Cookie，也不是登录认证。

### main（函数/方法）

位置：[streamlit_app.py 第 56 行](../../src/streamlit_app.py#L56)。

```python
async def main() -> None:
```

配置页面、创建并缓存客户端、恢复或新建会话，构建侧栏模型/智能体/流式设置，回放历史并接收输入。流式模式调用 astream 和 draw_messages，非流式调用 ainvoke；完成后刷新界面并显示评价入口。

**关键调用导航**：`get_or_create_user_id`、`agent_client.get_history`、`architecture_dialog`、`share_chat_dialog`、`draw_messages`、`amessage_iter`、`st.chat_input`、`agent_client.astream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### main.architecture_dialog（函数/方法）

位置：[streamlit_app.py 第 165 行](../../src/streamlit_app.py#L165)。

```python
def architecture_dialog() -> None:
```

侧栏内定义的弹窗函数，显示上游项目架构图片和说明链接；它不是根据当前电商源码自动生成的架构图。

### main.share_chat_dialog（函数/方法）

位置：[streamlit_app.py 第 183 行](../../src/streamlit_app.py#L183)。

```python
def share_chat_dialog() -> None:
```

从公开的 st.context.url 取得页面地址，失败回退环境配置或本地地址；清除原查询参数后拼接 thread_id 与 user_id，展示可恢复会话的分享链接。

**关键调用导航**：`st.info`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### main.amessage_iter（函数/方法）

位置：[streamlit_app.py 第 239 行](../../src/streamlit_app.py#L239)。

```python
async def amessage_iter() -> AsyncGenerator[ChatMessage, None]:
```

把已有消息列表逐条 yield 成异步生成器，让历史回放复用与实时流相同的渲染函数。

### draw_messages（函数/方法）

位置：[streamlit_app.py 第 318 行](../../src/streamlit_app.py#L318)。

```python
async def draw_messages( messages_agen: AsyncGenerator[ChatMessage | str, None], is_new: bool = False, ) -> None:
```

消费 ChatMessage/字符串混合异步流：字符串累积为实时文本，human/ai/tool/custom 分别渲染。按工具调用 ID 匹配结果并展示状态，交接工具递归显示子智能体，任务事件用 TaskDataStatus 聚合。人工确认提示先于工具结果时暂存到 pending_msg，恢复后单独出现的工具结果也可显示；is_new 决定是否写入会话历史。

**参数理解**：

- `messages_agen`：可逐条消费的异步消息/文本流。
- `is_new`：是否为实时新消息；新消息需要加入会话历史。

**关键调用导航**：`status.add_and_draw_task_data`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### handle_feedback（函数/方法）

位置：[streamlit_app.py 第 514 行](../../src/streamlit_app.py#L514)。

```python
async def handle_feedback() -> None:
```

用最近消息 run_id 绑定星级控件，将 0～4 的选项映射为 0.2～1.0 分数；只在运行 ID 或分数变化时调用反馈接口，避免刷新重复提交，并提示记录成功或失败。

**关键调用导航**：`st.feedback`、`agent_client.acreate_feedback`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### handle_sub_agent_msgs（函数/方法）

位置：[streamlit_app.py 第 544 行](../../src/streamlit_app.py#L544)。

```python
async def handle_sub_agent_msgs(messages_agen, status, is_new):
```

消费子智能体交接后的消息，在嵌套状态容器中显示内容、工具输入和结果；遇 transfer_to 递归，遇 transfer_back_to 消费返回事件并结束当前层。依赖流包含明确交接返回标记。

**参数理解**：

- `messages_agen`：可逐条消费的异步消息/文本流。
- `status`：当前子智能体或任务的 Streamlit 状态容器。
- `is_new`：是否为实时新消息；新消息需要加入会话历史。
