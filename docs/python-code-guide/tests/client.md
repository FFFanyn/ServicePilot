# tests/client：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

客户端请求组装、流解析、反馈和历史查询的测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [conftest.py](../../../tests/client/conftest.py) | 本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。 | 1 |
| [test_client.py](../../../tests/client/test_client.py) | 针对 客户端 HTTP 和 SSE 契约 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 10 |

## 阅读时先掌握的关系

通过 Mock 替换 httpx，验证请求字段、响应解析与异常包装。这里的工具调用和 token 是预设数据，不会真正请求模型。

## conftest.py

源码：[tests/client/conftest.py](../../../tests/client/conftest.py)

本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。

### agent_client（函数/方法）

位置：[conftest.py 第 7 行](../../../tests/client/conftest.py#L7)。

```python
def agent_client(mock_env):
```

在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

**关键调用导航**：`ac.update_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_client.py

源码：[tests/client/test_client.py](../../../tests/client/test_client.py)

针对 客户端 HTTP 和 SSE 契约 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_init（函数/方法）

位置：[test_client.py 第 13 行](../../../tests/client/test_client.py#L13)。

```python
def test_init(mock_env):
```

检查客户端默认地址、超时和显式构造参数的保存，不依赖真实后端。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

**关键调用导航**：`client.update_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_headers（函数/方法）

位置：[test_client.py 第 32 行](../../../tests/client/test_client.py#L32)。

```python
def test_headers(mock_env):
```

有无 AUTH_SECRET 时分别检查空请求头和 Bearer 头。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

### test_invoke（函数/方法）

位置：[test_client.py 第 44 行](../../../tests/client/test_client.py#L44)。

```python
def test_invoke(agent_client):
```

替换同步 HTTP POST，检查消息转换、可选请求字段及 HTTP 500 包装为 AgentClientError。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.invoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_ainvoke（函数/方法）

位置：[test_client.py 第 85 行](../../../tests/client/test_client.py#L85)。

```python
async def test_ainvoke(agent_client):
```

异步版请求构造、ChatMessage 转换与 HTTP 错误包装检查。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_stream（函数/方法）

位置：[test_client.py 第 123 行](../../../tests/client/test_client.py#L123)。

```python
def test_stream(agent_client):
```

模拟 SSE HTTP 流，检查 token 顺序、完整消息及请求失败的统一异常。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_astream（函数/方法）

位置：[test_client.py 第 175 行](../../../tests/client/test_client.py#L175)。

```python
async def test_astream(agent_client):
```

模拟异步客户端流，检查逐 token 和最终消息产出以及 HTTP 异常传播。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`async_events`、`agent_client.astream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_astream.async_events（函数/方法）

位置：[test_client.py 第 191 行](../../../tests/client/test_client.py#L191)。

```python
async def async_events():
```

逐条 yield 预设 SSE 文本行，模拟异步 response.aiter_lines。

### test_acreate_feedback（函数/方法）

位置：[test_client.py 第 241 行](../../../tests/client/test_client.py#L241)。

```python
async def test_acreate_feedback(agent_client):
```

捕获评价 POST 参数，检查 run_id、key、score、kwargs 透传，HTTP 失败应包装统一异常。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.acreate_feedback`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_history（函数/方法）

位置：[test_client.py 第 269 行](../../../tests/client/test_client.py#L269)。

```python
def test_get_history(agent_client):
```

模拟历史查询响应，检查 ChatHistory 消息角色与数量，并验证失败包装。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.get_history`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_info（函数/方法）

位置：[test_client.py 第 298 行](../../../tests/client/test_client.py#L298)。

```python
def test_info(agent_client):
```

检查 /info 缓存及默认智能体回退，非法选择报错，未选择智能体时调用被拒绝。

**参数理解**：

- `agent_client`：在干净环境中创建不立即请求 /info 的测试客户端，并指定测试智能体，供请求和流测试复用。

**关键调用导航**：`agent_client.retrieve_info`、`agent_client.update_agent`、`agent_client.invoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
