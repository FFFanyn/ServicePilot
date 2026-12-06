# src/client：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

HTTP 客户端，封装请求模型、鉴权头、同步和异步调用、SSE 解析。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/client/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [client.py](../../../src/client/client.py) | 供网页与 Python 调用方使用的客户端，统一管理服务发现、请求、SSE、历史和反馈。 | 11 |

## 阅读时先掌握的关系

客户端输出流是混合类型：字符串表示增量 token，ChatMessage 表示完整消息、工具结果或自定义事件。前端先显示 token，收到完整消息时应更新同一段正文，避免重复追加。

_parse_stream_line 对非数据行与 [DONE] 均返回 None，而上层 stream/astream 对 None 会结束。因此这是一套面向当前服务输出的简化 SSE 解析器，不支持任意 SSE 注释、event/id 字段或多行 data 协议。

所有调用依赖服务已启动；初始化默认也会同步请求 /info。HTTPError 多数被包装为 AgentClientError，JSON 校验等错误不一定都走同一包装。

## __init__.py

源码：[src/client/__init__.py](../../../src/client/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = ["AgentClient", "AgentClientError"]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## client.py

源码：[src/client/client.py](../../../src/client/client.py)

供网页与 Python 调用方使用的客户端，统一管理服务发现、请求、SSE、历史和反馈。

### AgentClientError（类）

位置：[client.py 第 19 行](../../../src/client/client.py#L19)。

```python
class AgentClientError(Exception):
```

客户端统一业务异常，用来包装 HTTP 请求失败、未选择智能体或智能体不存在等情况。

**字段或枚举定义摘录**：

```python
    pass
```

### AgentClient（类）

位置：[client.py 第 23 行](../../../src/client/client.py#L23)。

```python
class AgentClient:
```

封装 FastAPI HTTP/SSE 协议，向上提供同步和异步聊天、历史和反馈调用。

**本类方法**：`__init__`、`_headers`、`retrieve_info`、`update_agent`、`ainvoke`、`invoke`、`_parse_stream_line`、`stream`、`astream`、`acreate_feedback`、`get_history`，逐项见后文。

### AgentClient.__init__（函数/方法）

位置：[client.py 第 26 行](../../../src/client/client.py#L26)。

```python
def __init__( self, base_url: str = "http://0.0.0.0", agent: str | None = None, timeout: float | None = None, get_info: bool = True, ) -> None:
```

保存地址、超时和 AUTH_SECRET，可选择初始化时读取 /info；若给定 agent 再校验并切换。get_info=True 时构造本身会发送 HTTP 请求。

**参数理解**：

- `base_url`：Agent 服务基础地址。
- `agent`：智能体名称或客户端目标，具体类型见签名。
- `timeout`：HTTP 请求等待时长。
- `get_info`：构造客户端时是否立即拉取服务元数据。

**关键调用导航**：`self.retrieve_info`、`self.update_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### AgentClient._headers（函数/方法）

位置：[client.py 第 54 行](../../../src/client/client.py#L54)。

```python
def _headers(self) -> dict[str, str]:
```

按实例保存的 auth_secret 生成可选 Authorization: Bearer 请求头；没有密钥则返回空字典。

### AgentClient.retrieve_info（函数/方法）

位置：[client.py 第 60 行](../../../src/client/client.py#L60)。

```python
def retrieve_info(self) -> None:
```

同步 GET /info，校验 ServiceMetadata 并缓存；当前智能体缺失或不再可用时回退服务默认值。HTTP 错误包装为 AgentClientError。

### AgentClient.update_agent（函数/方法）

位置：[client.py 第 75 行](../../../src/client/client.py#L75)。

```python
def update_agent(self, agent: str, verify: bool = True) -> None:
```

可选择根据已缓存或重新读取的服务元数据验证 agent 名，成功后更新默认目标；verify=False 时不校验。

**参数理解**：

- `agent`：智能体名称或客户端目标，具体类型见签名。
- `verify`：切换智能体时是否校验服务可用列表。

**关键调用导航**：`self.retrieve_info`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### AgentClient.ainvoke（函数/方法）

位置：[client.py 第 86 行](../../../src/client/client.py#L86)。

```python
async def ainvoke( self, message: str, model: str | None = None, thread_id: str | None = None, user_id: str | None = None, agent_config: dict[str, Any] | None = None, ) -> ChatMessage:
```

将消息、模型、会话、用户及扩展配置组装为 UserInput，以异步 POST 调用选定智能体的 /invoke；返回校验后的 ChatMessage。没有智能体或 HTTP 失败时抛 AgentClientError。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `model`：注入的模型对象，便于复用或用假模型测试。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `agent_config`：传给图的扩展配置，服务禁止覆盖保留标识字段。

### AgentClient.invoke（函数/方法）

位置：[client.py 第 132 行](../../../src/client/client.py#L132)。

```python
def invoke( self, message: str, model: str | None = None, thread_id: str | None = None, user_id: str | None = None, agent_config: dict[str, Any] | None = None, ) -> ChatMessage:
```

同步版非流式调用；请求字段与异步版一致，使用 httpx.post 返回最终消息或中断提示。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `model`：注入的模型对象，便于复用或用假模型测试。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `agent_config`：传给图的扩展配置，服务禁止覆盖保留标识字段。

### AgentClient._parse_stream_line（函数/方法）

位置：[client.py 第 177 行](../../../src/client/client.py#L177)。

```python
def _parse_stream_line(self, line: str) -> ChatMessage | str | None:
```

解析以 data: 开头的单行 SSE，message 转 ChatMessage、token 返回字符串、error 转 AI 错误消息；[DONE] 或非数据行返回 None。JSON 或消息校验失败抛异常。

**参数理解**：

- `line`：单行 SSE 文本。

### AgentClient.stream（函数/方法）

位置：[client.py 第 202 行](../../../src/client/client.py#L202)。

```python
def stream( self, message: str, model: str | None = None, thread_id: str | None = None, user_id: str | None = None, agent_config: dict[str, Any] | None = None, stream_tokens: bool = True, ) -> Generator[ChatMessage | str, None, None]:
```

构造 StreamInput 并同步打开 HTTP 流，逐行解析并 yield token 或 ChatMessage，遇到解析返回 None 时结束；包装 HTTP 错误。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `model`：注入的模型对象，便于复用或用假模型测试。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `agent_config`：传给图的扩展配置，服务禁止覆盖保留标识字段。
- `stream_tokens`：是否向客户端输出增量 token。

**关键调用导航**：`httpx.stream`、`self._parse_stream_line`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### AgentClient.astream（函数/方法）

位置：[client.py 第 259 行](../../../src/client/client.py#L259)。

```python
async def astream( self, message: str, model: str | None = None, thread_id: str | None = None, user_id: str | None = None, agent_config: dict[str, Any] | None = None, stream_tokens: bool = True, ) -> AsyncGenerator[ChatMessage | str, None]:
```

异步打开 SSE 流并迭代响应行，输出消息和非空 token；字段和同步版相同，HTTP 失败包装 AgentClientError。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `model`：注入的模型对象，便于复用或用假模型测试。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `agent_config`：传给图的扩展配置，服务禁止覆盖保留标识字段。
- `stream_tokens`：是否向客户端输出增量 token。

**关键调用导航**：`client.stream`、`self._parse_stream_line`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### AgentClient.acreate_feedback（函数/方法）

位置：[client.py 第 319 行](../../../src/client/client.py#L319)。

```python
async def acreate_feedback( self, run_id: str, key: str, score: float, kwargs: dict[str, Any] = {} ) -> None:
```

组装 Feedback 后异步 POST /feedback，只检查请求是否成功，不返回消息对象；评价实际由服务写入 LangSmith。

**参数理解**：

- `run_id`：一次运行或任务实例标识，用于状态或反馈关联。
- `key`：评价类型键或存储键，按函数上下文区分。
- `score`：反馈分数。
- `kwargs`：向目标 API 透传的附加关键字参数。

### AgentClient.get_history（函数/方法）

位置：[client.py 第 343 行](../../../src/client/client.py#L343)。

```python
def get_history(self, thread_id: str) -> ChatHistory:
```

同步 POST /history 携带 thread_id，返回校验后的 ChatHistory；HTTP 异常包装为 AgentClientError。

**参数理解**：

- `thread_id`：会话标识，用于读取与恢复同一图检查点。
