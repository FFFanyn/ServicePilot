# src/agents/bg_task_agent：Python 源码详解

[返回总索引](../../README.md)

## 本目录负责什么

后台任务示例：用自定义流事件报告进度，再调用模型作答。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [bg_task_agent.py](../../../../src/agents/bg_task_agent/bg_task_agent.py) | 后台任务流示例，先发送模拟进度，再运行聊天模型；模块顶层构造并编译两节点图。 | 3 |
| [task.py](../../../../src/agents/bg_task_agent/task.py) | 把后台任务状态变化封装为 TaskData/CustomData，统一发送进度消息。 | 5 |

## 阅读时先掌握的关系

图顺序为 bg_task → model → 结束。Task.start/write_data/finish 的自定义事件由 writer 推送，不需要把每个进度事件都追加到 messages。

示例用 asyncio.sleep 模拟耗时，并没有创建真正的任务队列或独立后台 worker。方法中的 data={} 是可变默认参数；当前代码只读取该字典，后续维护时若在函数中修改它就可能产生跨调用状态共享。

## bg_task_agent.py

源码：[src/agents/bg_task_agent/bg_task_agent.py](../../../../src/agents/bg_task_agent/bg_task_agent.py)

后台任务流示例，先发送模拟进度，再运行聊天模型；模块顶层构造并编译两节点图。

### AgentState（类）

位置：[bg_task_agent.py 第 13 行](../../../../src/agents/bg_task_agent/bg_task_agent.py#L13)。

```python
class AgentState(MessagesState, total=False):
```

消息型状态，供后台任务节点和模型节点传递对话。

### wrap_model（函数/方法）

位置：[bg_task_agent.py 第 20 行](../../../../src/agents/bg_task_agent/bg_task_agent.py#L20)。

```python
def wrap_model(model: BaseChatModel) -> RunnableSerializable[AgentState, AIMessage]:
```

从状态提取 messages，直接传给模型，没有额外系统提示或工具绑定。

**参数理解**：

- `model`：注入的模型对象，便于复用或用假模型测试。

### acall_model（函数/方法）

位置：[bg_task_agent.py 第 28 行](../../../../src/agents/bg_task_agent/bg_task_agent.py#L28)。

```python
async def acall_model(state: AgentState, config: RunnableConfig) -> AgentState:
```

从运行配置选择模型并异步响应，将结果作为消息增量返回。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `config`：图运行配置，常含 configurable 中的会话、用户、模型参数。

**关键调用导航**：`get_model`、`wrap_model`、`model_runnable.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### bg_task（函数/方法）

位置：[bg_task_agent.py 第 37 行](../../../../src/agents/bg_task_agent/bg_task_agent.py#L37)。

```python
async def bg_task(state: AgentState, writer: StreamWriter) -> AgentState:
```

构造两个演示任务，每隔两秒发送启动、进度和结束事件；一个成功、一个失败。返回空 messages，进度通过 writer 的自定义流输出。

**参数理解**：

- `state`：图当前状态，通常包含 messages 及本图扩展字段。
- `writer`：LangGraph 自定义流写入器。

**关键调用导航**：`task1.start`、`task2.start`、`task1.write_data`、`task2.finish`、`task1.finish`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## task.py

源码：[src/agents/bg_task_agent/task.py](../../../../src/agents/bg_task_agent/task.py)

把后台任务状态变化封装为 TaskData/CustomData，统一发送进度消息。

### Task（类）

位置：[task.py 第 11 行](../../../../src/agents/bg_task_agent/task.py#L11)。

```python
class Task:
```

后台任务事件包装器，维护任务 UUID、状态、结果及默认流写入器。

**本类方法**：`__init__`、`_generate_and_dispatch_message`、`start`、`write_data`、`finish`，逐项见后文。

### Task.__init__（函数/方法）

位置：[task.py 第 12 行](../../../../src/agents/bg_task_agent/task.py#L12)。

```python
def __init__(self, task_name: str, writer: StreamWriter | None = None) -> None:
```

保存任务名，生成独立 UUID，状态初始为 new，结果为空，并保存可选 writer。

**参数理解**：

- `task_name`：后台任务显示名称。
- `writer`：LangGraph 自定义流写入器。

### Task._generate_and_dispatch_message（函数/方法）

位置：[task.py 第 19 行](../../../../src/agents/bg_task_agent/task.py#L19)。

```python
def _generate_and_dispatch_message(self, writer: StreamWriter | None, data: dict):
```

根据当前状态构造 TaskData，再包装成 CustomData；有 writer 就立即推送，同时返回可存入图历史的消息。优先使用本次传入的 writer，其次使用实例默认 writer。

**参数理解**：

- `writer`：LangGraph 自定义流写入器。
- `data`：任务事件或自定义消息的附加字典。

**关键调用导航**：`task_custom_data.dispatch`、`task_custom_data.to_langchain`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Task.start（函数/方法）

位置：[task.py 第 32 行](../../../../src/agents/bg_task_agent/task.py#L32)。

```python
def start(self, writer: StreamWriter | None = None, data: dict = {}) -> BaseMessage:
```

设置状态为 new，发送启动事件并返回对应消息。

**参数理解**：

- `writer`：LangGraph 自定义流写入器。
- `data`：任务事件或自定义消息的附加字典。

**关键调用导航**：`self._generate_and_dispatch_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Task.write_data（函数/方法）

位置：[task.py 第 37 行](../../../../src/agents/bg_task_agent/task.py#L37)。

```python
def write_data(self, writer: StreamWriter | None = None, data: dict = {}) -> BaseMessage:
```

已完成任务禁止再输出，抛 ValueError；否则改为 running 并推送进度数据。

**参数理解**：

- `writer`：LangGraph 自定义流写入器。
- `data`：任务事件或自定义消息的附加字典。

**关键调用导航**：`self._generate_and_dispatch_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Task.finish（函数/方法）

位置：[task.py 第 44 行](../../../../src/agents/bg_task_agent/task.py#L44)。

```python
def finish( self, result: Literal["success", "error"], writer: StreamWriter | None = None, data: dict = {}, ) -> BaseMessage:
```

把任务设为 complete，记录 success/error 结果并发送结束事件；返回自定义消息。

**参数理解**：

- `result`：任务完成结果，通常为 success/error。
- `writer`：LangGraph 自定义流写入器。
- `data`：任务事件或自定义消息的附加字典。

**关键调用导航**：`self._generate_and_dispatch_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
