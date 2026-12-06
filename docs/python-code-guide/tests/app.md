# tests/app：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

用 Streamlit AppTest 检查界面、历史恢复、流式显示和确认提示。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [conftest.py](../../../tests/app/conftest.py) | 本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。 | 1 |
| [test_streamlit_app.py](../../../tests/app/test_streamlit_app.py) | 针对 聊天页面、工具流与多智能体显示 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 20 |

## 阅读时先掌握的关系

测试用假 AgentClient 运行界面，重点检查 Streamlit 控件与消息渲染。真实后端的连通性由 integration 测试另行覆盖。

同一测试里的 amessage_iter 是局部异步消息源，不是额外的业务接口。test_app_feedback 当前只有 pass，没有有效断言。

## conftest.py

源码：[tests/app/conftest.py](../../../tests/app/conftest.py)

本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。

### mock_agent_client（函数/方法）

位置：[conftest.py 第 10 行](../../../tests/app/conftest.py#L10)。

```python
def mock_agent_client(mock_env):
```

替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

## test_streamlit_app.py

源码：[tests/app/test_streamlit_app.py](../../../tests/app/test_streamlit_app.py)

针对 聊天页面、工具流与多智能体显示 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_app_simple_non_streaming（函数/方法）

位置：[test_streamlit_app.py 第 15 行](../../../tests/app/test_streamlit_app.py#L15)。

```python
def test_app_simple_non_streaming(mock_agent_client):
```

关闭流式并模拟一次回复，检查欢迎语、用户输入、助手正文以及界面无异常。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_settings（函数/方法）

位置：[test_streamlit_app.py 第 40 行](../../../tests/app/test_streamlit_app.py#L40)。

```python
def test_app_settings(mock_agent_client):
```

操作侧栏模型与智能体选择，检查客户端目标更新、请求参数及最终界面显示。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_thread_id_history（函数/方法）

位置：[test_streamlit_app.py 第 78 行](../../../tests/app/test_streamlit_app.py#L78)。

```python
def test_app_thread_id_history(mock_agent_client):
```

通过查询参数指定会话，检查从客户端恢复的用户/AI 历史及 thread_id。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_feedback（函数/方法）

位置：[test_streamlit_app.py 第 102 行](../../../tests/app/test_streamlit_app.py#L102)。

```python
def test_app_feedback(mock_agent_client):
```

此函数当前为占位实现，没有有效断言，不能据此认定反馈控件已被覆盖。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_streaming（函数/方法）

位置：[test_streamlit_app.py 第 109 行](../../../tests/app/test_streamlit_app.py#L109)。

```python
async def test_app_streaming(mock_agent_client):
```

提供包含工具调用、工具结果、token 和最终消息的混合流，检查输入/输出状态框及最终正文正确显示。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 125 行](../../../tests/app/test_streamlit_app.py#L125)。

```python
async def amessage_iter() -> AsyncGenerator[ChatMessage, None]:
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。

### test_app_streaming_hitl_interrupt_without_tool_result（函数/方法）

位置：[test_streamlit_app.py 第 151 行](../../../tests/app/test_streamlit_app.py#L151)。

```python
async def test_app_streaming_hitl_interrupt_without_tool_result(mock_agent_client):
```

流中工具请求后直接出现确认提示，检查界面标记等待批准并保留提示，不把它吞作工具结果。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming_hitl_interrupt_without_tool_result.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 172 行](../../../tests/app/test_streamlit_app.py#L172)。

```python
async def amessage_iter() -> AsyncGenerator[ChatMessage, None]:
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。

### test_app_streaming_standalone_tool_result_after_hitl_resume（函数/方法）

位置：[test_streamlit_app.py 第 188 行](../../../tests/app/test_streamlit_app.py#L188)。

```python
async def test_app_streaming_standalone_tool_result_after_hitl_resume(mock_agent_client):
```

模拟恢复后只有独立工具结果和最终回复，检查可显示工具结果并呈现工单编号。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming_standalone_tool_result_after_hitl_resume.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 200 行](../../../tests/app/test_streamlit_app.py#L200)。

```python
async def amessage_iter() -> AsyncGenerator[ChatMessage, None]:
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。

### test_app_init_error（函数/方法）

位置：[test_streamlit_app.py 第 216 行](../../../tests/app/test_streamlit_app.py#L216)。

```python
async def test_app_init_error(mock_agent_client):
```

模拟客户端生成响应时报 AgentClientError，检查页面显示错误且不产生未捕获异常；函数名虽叫 init，断言关注生成阶段错误。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_new_chat_btn（函数/方法）

位置：[test_streamlit_app.py 第 235 行](../../../tests/app/test_streamlit_app.py#L235)。

```python
def test_app_new_chat_btn(mock_agent_client):
```

点击新聊天，检查重新生成会话 ID 并正常重绘页面。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### test_app_share_resume_dialog（函数/方法）

位置：[test_streamlit_app.py 第 245 行](../../../tests/app/test_streamlit_app.py#L245)。

```python
def test_app_share_resume_dialog(mock_agent_client):
```

打开分享/恢复弹窗，检查链接包含可恢复会话所需标识，并兼容当前 URL 读取方式。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。

### multi_agent_messages（函数/方法）

位置：[test_streamlit_app.py 第 256 行](../../../tests/app/test_streamlit_app.py#L256)。

```python
def multi_agent_messages():
```

构造带 transfer_to、普通工具和 transfer_back_to 的多智能体消息样本，供顺序与嵌套渲染测试复用。

### test_app_streaming_single_sub_agent（函数/方法）

位置：[test_streamlit_app.py 第 395 行](../../../tests/app/test_streamlit_app.py#L395)。

```python
async def test_app_streaming_single_sub_agent(mock_agent_client, multi_agent_messages):
```

检查单个子智能体的交接、状态内容、工具输入输出与最终回复。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。
- `multi_agent_messages`：构造带 transfer_to、普通工具和 transfer_back_to 的多智能体消息样本，供顺序与嵌套渲染测试复用。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming_single_sub_agent.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 406 行](../../../tests/app/test_streamlit_app.py#L406)。

```python
async def amessage_iter():
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。

### test_app_streaming_sequential_sub_agents（函数/方法）

位置：[test_streamlit_app.py 第 465 行](../../../tests/app/test_streamlit_app.py#L465)。

```python
async def test_app_streaming_sequential_sub_agents(mock_agent_client, multi_agent_messages):
```

检查两个顺序子智能体在各自状态容器内呈现，避免消息串入错误容器。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。
- `multi_agent_messages`：构造带 transfer_to、普通工具和 transfer_back_to 的多智能体消息样本，供顺序与嵌套渲染测试复用。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming_sequential_sub_agents.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 475 行](../../../tests/app/test_streamlit_app.py#L475)。

```python
async def amessage_iter():
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。

### test_app_streaming_nested_sub_agents（函数/方法）

位置：[test_streamlit_app.py 第 555 行](../../../tests/app/test_streamlit_app.py#L555)。

```python
async def test_app_streaming_nested_sub_agents(mock_agent_client, multi_agent_messages):
```

检查子智能体内部再次委托时递归显示嵌套状态和工具结果，并正确返回上层主回复。

**参数理解**：

- `mock_agent_client`：替换客户端构造器并提供固定 ServiceMetadata，使 AppTest 无需后端服务；yield 后恢复替换。
- `multi_agent_messages`：构造带 transfer_to、普通工具和 transfer_back_to 的多智能体消息样本，供顺序与嵌套渲染测试复用。

**关键调用导航**：`amessage_iter`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_app_streaming_nested_sub_agents.amessage_iter（函数/方法）

位置：[test_streamlit_app.py 第 565 行](../../../tests/app/test_streamlit_app.py#L565)。

```python
async def amessage_iter():
```

当前测试内部的异步消息生成器，按样本顺序逐条 yield，模拟客户端的实时 SSE 解析输出；外层用例据此验证渲染行为。
