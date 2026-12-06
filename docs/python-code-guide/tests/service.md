# tests/service：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

服务接口、鉴权、生命周期、SSE 消息和中断解析的测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [conftest.py](../../../tests/service/conftest.py) | 本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。 | 6 |
| [test_auth.py](../../../tests/service/test_auth.py) | 针对 Bearer 鉴权 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_service.py](../../../tests/service/test_service.py) | 针对 FastAPI 接口 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 19 |
| [test_service_e2e.py](../../../tests/service/test_service_e2e.py) | 针对 图到客户端的消息协议 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 5 |
| [test_service_lifespan.py](../../../tests/service/test_service_lifespan.py) | 针对 启动资源生命周期 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 7 |
| [test_service_message_generator.py](../../../tests/service/test_service_message_generator.py) | 针对 主管层级消息流 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_service_streaming.py](../../../tests/service/test_service_streaming.py) | 针对 AI 消息字段过滤 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_ticket_interrupt.py](../../../tests/service/test_ticket_interrupt.py) | 针对 工单中断提取 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_utils.py](../../../tests/service/test_utils.py) | 针对 消息转换 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |

## 阅读时先掌握的关系

大多数用例替换图、配置、数据库或外部追踪客户端，检查的是协议和编排。test_service_e2e 通过 TestClient 联通真实客户端解析，但仍使用固定图；不能等同于真实 DeepSeek/MySQL 的端到端验证。

生命周期用例的失败图可由假 get_agent 返回；真实加载失败后 get_agent 可能抛错，阅读断言时应保留这一边界。

## conftest.py

源码：[tests/service/conftest.py](../../../tests/service/conftest.py)

本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。

### test_client（函数/方法）

位置：[conftest.py 第 11 行](../../../tests/service/conftest.py#L11)。

```python
def test_client():
```

创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

### mock_agent（函数/方法）

位置：[conftest.py 第 17 行](../../../tests/service/conftest.py#L17)。

```python
def mock_agent():
```

构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### mock_settings（函数/方法）

位置：[conftest.py 第 29 行](../../../tests/service/conftest.py#L29)。

```python
def mock_settings(mock_env):
```

在隔离环境下替换服务引用的 settings，供鉴权与元数据用例覆盖配置。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

### mock_httpx（函数/方法）

位置：[conftest.py 第 36 行](../../../tests/service/conftest.py#L36)。

```python
def mock_httpx():
```

在 TestClient 生命周期中替换 httpx.stream/get，把客户端 HTTP 请求重定向到进程内应用，实现协议端到端测试。

### mock_httpx.mock_stream（函数/方法）

位置：[conftest.py 第 41 行](../../../tests/service/conftest.py#L41)。

```python
def mock_stream(method: str, url: str, **kwargs):
```

剥离固定基础 URL 后把流式请求转交 TestClient.stream。

**关键调用导航**：`client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### mock_httpx.mock_get（函数/方法）

位置：[conftest.py 第 46 行](../../../tests/service/conftest.py#L46)。

```python
def mock_get(url: str, **kwargs):
```

剥离基础 URL 后转交 TestClient.get，用于服务发现请求。

## test_auth.py

源码：[tests/service/test_auth.py](../../../tests/service/test_auth.py)

针对 Bearer 鉴权 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_no_auth_secret（函数/方法）

位置：[test_auth.py 第 4 行](../../../tests/service/test_auth.py#L4)。

```python
def test_no_auth_secret(mock_settings, mock_agent, test_client):
```

未配置鉴权密钥时，有无 Authorization 都应可访问测试接口。

**参数理解**：

- `mock_settings`：在隔离环境下替换服务引用的 settings，供鉴权与元数据用例覆盖配置。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。
- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

### test_auth_secret_correct（函数/方法）

位置：[test_auth.py 第 19 行](../../../tests/service/test_auth.py#L19)。

```python
def test_auth_secret_correct(mock_settings, mock_agent, test_client):
```

配置密钥后，正确 Bearer 凭据应获得 HTTP 200。

**参数理解**：

- `mock_settings`：在隔离环境下替换服务引用的 settings，供鉴权与元数据用例覆盖配置。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。
- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

### test_auth_secret_incorrect（函数/方法）

位置：[test_auth.py 第 30 行](../../../tests/service/test_auth.py#L30)。

```python
def test_auth_secret_incorrect(mock_settings, mock_agent, test_client):
```

缺少或错误 Bearer 凭据必须返回 HTTP 401。

**参数理解**：

- `mock_settings`：在隔离环境下替换服务引用的 settings，供鉴权与元数据用例覆盖配置。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。
- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

## test_service.py

源码：[tests/service/test_service.py](../../../tests/service/test_service.py)

针对 FastAPI 接口 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_invoke（函数/方法）

位置：[test_service.py 第 14 行](../../../tests/service/test_service.py#L14)。

```python
def test_invoke(test_client, mock_agent) -> None:
```

模拟图最终响应，检查 /invoke 把用户输入正确传给图并返回 AI 消息。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_invoke_custom_agent（函数/方法）

位置：[test_service.py 第 31 行](../../../tests/service/test_service.py#L31)。

```python
def test_invoke_custom_agent(test_client, mock_agent) -> None:
```

替换按键取图逻辑，检查带 agent_id 的路由实际调用指定智能体。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_invoke_custom_agent.agent_lookup（函数/方法）

位置：[test_service.py 第 48 行](../../../tests/service/test_service.py#L48)。

```python
def agent_lookup(agent_id):
```

测试中的注册表替身，按请求键返回自定义图或默认图。

### test_invoke_model_param（函数/方法）

位置：[test_service.py 第 69 行](../../../tests/service/test_service.py#L69)。

```python
def test_invoke_model_param(test_client, mock_agent) -> None:
```

合法 model 应进入 config.configurable，非法模型值应由请求验证返回 422。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_invoke_no_model_param_uses_none_default（函数/方法）

位置：[test_service.py 第 95 行](../../../tests/service/test_service.py#L95)。

```python
def test_invoke_no_model_param_uses_none_default(test_client, mock_agent) -> None:
```

没有传 model 时不在 configurable 中额外插入该键，保留智能体自身默认逻辑。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_invoke_custom_agent_config（函数/方法）

位置：[test_service.py 第 115 行](../../../tests/service/test_service.py#L115)。

```python
def test_invoke_custom_agent_config(test_client, mock_agent) -> None:
```

检查扩展配置透传，同时覆盖保留键时返回 422。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_invoke_interrupt（函数/方法）

位置：[test_service.py 第 147 行](../../../tests/service/test_service.py#L147)。

```python
def test_invoke_interrupt(test_client, mock_agent) -> None:
```

模拟图产生中断，检查接口返回中断提示而非普通最后消息。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_feedback（函数/方法）

位置：[test_service.py 第 170 行](../../../tests/service/test_service.py#L170)。

```python
def test_feedback(mock_client: langsmith.Client, test_client) -> None:
```

替换 LangSmith 客户端，检查评价请求返回 success 且调用反馈写入。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

### test_history（函数/方法）

位置：[test_service.py 第 188 行](../../../tests/service/test_service.py#L188)。

```python
def test_history(test_client, mock_agent) -> None:
```

模拟检查点历史，检查 /history 转换并返回用户和 AI 消息。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

### test_stream（函数/方法）

位置：[test_service.py 第 217 行](../../../tests/service/test_service.py#L217)。

```python
async def test_stream(test_client, mock_agent) -> None:
```

模拟图更新和 token 事件，检查 SSE 包含全部 token 与完整最终消息。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

**关键调用导航**：`test_client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_stream.mock_astream（函数/方法）

位置：[test_service.py 第 240 行](../../../tests/service/test_service.py#L240)。

```python
async def mock_astream(**kwargs):
```

外层用例的异步图流替身，逐个 yield 预设事件，分别构造含 token、仅消息或中断的输入场景。

### test_stream_no_tokens（函数/方法）

位置：[test_service.py 第 272 行](../../../tests/service/test_service.py#L272)。

```python
async def test_stream_no_tokens(test_client, mock_agent) -> None:
```

关闭 stream_tokens，检查仍有完整 message，但没有 token 事件。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

**关键调用导航**：`test_client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_stream_no_tokens.mock_astream（函数/方法）

位置：[test_service.py 第 295 行](../../../tests/service/test_service.py#L295)。

```python
async def mock_astream(**kwargs):
```

外层用例的异步图流替身，逐个 yield 预设事件，分别构造含 token、仅消息或中断的输入场景。

### test_stream_interrupt（函数/方法）

位置：[test_service.py 第 324 行](../../../tests/service/test_service.py#L324)。

```python
def test_stream_interrupt(test_client, mock_agent) -> None:
```

模拟流式中断，检查 SSE message 中包含中断提示。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_agent`：构造 AsyncMock 图，预置 ainvoke 的最终 values 结果，并替换服务取图入口；各用例可进一步设置状态与事件。

**关键调用导航**：`test_client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_stream_interrupt.mock_astream（函数/方法）

位置：[test_service.py 第 335 行](../../../tests/service/test_service.py#L335)。

```python
async def mock_astream(**kwargs):
```

外层用例的异步图流替身，逐个 yield 预设事件，分别构造含 token、仅消息或中断的输入场景。

### test_info（函数/方法）

位置：[test_service.py 第 359 行](../../../tests/service/test_service.py#L359)。

```python
def test_info(test_client, mock_settings) -> None:
```

替换注册表元数据与模型配置，检查默认值、列表和排序后的 /info 响应。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `mock_settings`：在隔离环境下替换服务引用的 settings，供鉴权与元数据用例覆盖配置。

### test_readiness_uses_sqlite_by_default（函数/方法）

位置：[test_service.py 第 380 行](../../../tests/service/test_service.py#L380)。

```python
def test_readiness_uses_sqlite_by_default(test_client, monkeypatch) -> None:
```

删除业务库后端环境变量，检查 /ready 返回默认 SQLite 就绪结构。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

### test_readiness_checks_mysql（函数/方法）

位置：[test_service.py 第 392 行](../../../tests/service/test_service.py#L392)。

```python
def test_readiness_checks_mysql(test_client, monkeypatch) -> None:
```

开启 MySQL 并替换健康检查，要求 /ready 透传其结果。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。
- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

### test_read_only_database_browser_endpoints（函数/方法）

位置：[test_service.py 第 406 行](../../../tests/service/test_service.py#L406)。

```python
def test_read_only_database_browser_endpoints(test_client) -> None:
```

替换表名与分页查询函数，检查 /database/tables 及表记录接口响应契约。

**参数理解**：

- `test_client`：创建 FastAPI TestClient，为接口测试提供进程内 HTTP 调用。

## test_service_e2e.py

源码：[tests/service/test_service_e2e.py](../../../tests/service/test_service_e2e.py)

针对 图到客户端的消息协议 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_messages_conversion（函数/方法）

位置：[test_service_e2e.py 第 39 行](../../../tests/service/test_service_e2e.py#L39)。

```python
def test_messages_conversion() -> None:
```

把固定的自定义事件、工具调用、工具结果和最终回答转为服务消息，检查顺序、角色、工具关联 ID 与 custom_data。

### static_messages（函数/方法）

位置：[test_service_e2e.py 第 71 行](../../../tests/service/test_service_e2e.py#L71)。

```python
async def static_messages(state: MessagesState, writer: StreamWriter) -> MessagesState:
```

固定图节点，先通过 writer 派发开头事件，再返回预设历史消息，用来覆盖 custom 与 updates 两路输出。

**关键调用导航**：`START_MESSAGE.dispatch`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### mock_database_settings（函数/方法）

位置：[test_service_e2e.py 第 84 行](../../../tests/service/test_service_e2e.py#L84)。

```python
def mock_database_settings(mock_env):
```

替换记忆层配置为测试使用的后端，隔离默认持久化依赖。

**参数理解**：

- `mock_env`：环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。

### test_agent_stream（函数/方法）

位置：[test_service_e2e.py 第 90 行](../../../tests/service/test_service_e2e.py#L90)。

```python
def test_agent_stream(mock_database_settings, mock_httpx):
```

将固定图接入服务，并让真实 AgentClient 通过 TestClient 读取流，比较实际消息与预期，验证跨图/服务/客户端的格式契约。

**参数理解**：

- `mock_database_settings`：替换记忆层配置为测试使用的后端，隔离默认持久化依赖。
- `mock_httpx`：在 TestClient 生命周期中替换 httpx.stream/get，把客户端 HTTP 请求重定向到进程内应用，实现协议端到端测试。

**关键调用导航**：`client.stream`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_agent_stream.agent_lookup（函数/方法）

位置：[test_service_e2e.py 第 99 行](../../../tests/service/test_service_e2e.py#L99)。

```python
def agent_lookup(agent_id):
```

按测试智能体键返回固定图，其他键返回 None，供服务取图入口替换使用。

## test_service_lifespan.py

源码：[tests/service/test_service_lifespan.py](../../../tests/service/test_service_lifespan.py)

针对 启动资源生命周期 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_lifespan（函数/方法）

位置：[test_service_lifespan.py 第 11 行](../../../tests/service/test_service_lifespan.py#L11)。

```python
async def test_lifespan(monkeypatch, caplog) -> None:
```

用假保存器、Store 和图对象验证启动时 setup、异步加载及存储注入，并检查一个加载函数报错时的日志。这里失败图仍可由替身 get_agent 返回，不能据此证明真实未加载图也可继续启动。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。
- `caplog`：捕获日志，供断言启动和失败路径。

**关键调用导航**：`service.lifespan`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_lifespan.FakeSaver（类）

位置：[test_service_lifespan.py 第 18 行](../../../tests/service/test_service_lifespan.py#L18)。

```python
class FakeSaver:
```

最小检查点替身，只保留 setup 以记录初始化调用。

**本类方法**：`setup`，逐项见后文。

### test_lifespan.FakeSaver.setup（函数/方法）

位置：[test_service_lifespan.py 第 19 行](../../../tests/service/test_service_lifespan.py#L19)。

```python
async def setup(self) -> None:
```

设置外层测试标记，证明生命周期执行了检查点 setup。

### test_lifespan.FakeStore（类）

位置：[test_service_lifespan.py 第 23 行](../../../tests/service/test_service_lifespan.py#L23)。

```python
class FakeStore:
```

最小长期 Store 替身，用于记录 setup。

**本类方法**：`setup`，逐项见后文。

### test_lifespan.FakeStore.setup（函数/方法）

位置：[test_service_lifespan.py 第 24 行](../../../tests/service/test_service_lifespan.py#L24)。

```python
async def setup(self) -> None:
```

设置外层标记，证明生命周期执行了 Store 初始化。

### test_lifespan.fake_initialize_database（函数/方法）

位置：[test_service_lifespan.py 第 32 行](../../../tests/service/test_service_lifespan.py#L32)。

```python
async def fake_initialize_database():
```

异步上下文替身，yield 固定保存器，替代真实数据库连接。

### test_lifespan.fake_initialize_store（函数/方法）

位置：[test_service_lifespan.py 第 36 行](../../../tests/service/test_service_lifespan.py#L36)。

```python
async def fake_initialize_store():
```

异步上下文替身，yield 固定 Store。

### test_lifespan.fake_load_agent（函数/方法）

位置：[test_service_lifespan.py 第 44 行](../../../tests/service/test_service_lifespan.py#L44)。

```python
async def fake_load_agent(agent_key: str) -> None:
```

模拟正常和异常两种加载分支，失败键主动抛出 boom，检查日志路径。

### test_lifespan.fake_get_agent（函数/方法）

位置：[test_service_lifespan.py 第 48 行](../../../tests/service/test_service_lifespan.py#L48)。

```python
def fake_get_agent(agent_key: str):
```

从外层假注册表返回图，供生命周期写入 checkpointer/store。

## test_service_message_generator.py

源码：[tests/service/test_service_message_generator.py](../../../tests/service/test_service_message_generator.py)

针对 主管层级消息流 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### FakeToolModel（类）

位置：[test_service_message_generator.py 第 12 行](../../../tests/service/test_service_message_generator.py#L12)。

```python
class FakeToolModel(FakeMessagesListChatModel):
```

预设多轮消息的工具模型替身，支持主管图的工具绑定需求。

**本类方法**：`__init__`、`bind_tools`，逐项见后文。

### FakeToolModel.__init__（函数/方法）

位置：[test_service_message_generator.py 第 15 行](../../../tests/service/test_service_message_generator.py#L15)。

```python
def __init__(self, responses: list[BaseMessage]):
```

把预定响应序列交给父类假模型，固定每轮输出。

**关键调用导航**：`__init__`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### FakeToolModel.bind_tools（函数/方法）

位置：[test_service_message_generator.py 第 18 行](../../../tests/service/test_service_message_generator.py#L18)。

```python
def bind_tools(self, tools, **kwargs):
```

直接返回假模型自身，避免真实提供方工具绑定改变预置结果。

### test_three_layer_supervisor_hierarchy_agent_with_fake_model（函数/方法）

位置：[test_service_message_generator.py 第 23 行](../../../tests/service/test_service_message_generator.py#L23)。

```python
async def test_three_layer_supervisor_hierarchy_agent_with_fake_model():
```

使用预设响应运行三级主管图，再消费服务 message_generator；逐项检查研究/数学交接、加法工具、返回控制权及最终答案，共同验证子图流顺序。

**关键调用导航**：`workflow`、`message_generator`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_service_streaming.py

源码：[tests/service/test_service_streaming.py](../../../tests/service/test_service_streaming.py)

针对 AI 消息字段过滤 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_create_ai_message_filters_and_passes_through（函数/方法）

位置：[test_service_streaming.py 第 33 行](../../../tests/service/test_service_streaming.py#L33)。

```python
def test_create_ai_message_filters_and_passes_through(parts, expected):
```

参数化传入有效字段与额外元数据，检查支持字段正确保留、额外字段被过滤。

**关键调用导航**：`_create_ai_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_create_ai_message_missing_required_content_raises（函数/方法）

位置：[test_service_streaming.py 第 45 行](../../../tests/service/test_service_streaming.py#L45)。

```python
def test_create_ai_message_missing_required_content_raises():
```

只有其他字段而缺少 content 时必须抛 ValidationError。

**关键调用导航**：`_create_ai_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_create_ai_message_empty_dict_raises（函数/方法）

位置：[test_service_streaming.py 第 59 行](../../../tests/service/test_service_streaming.py#L59)。

```python
def test_create_ai_message_empty_dict_raises():
```

空片段字典同样缺少必需字段，应报验证错误。

**关键调用导航**：`_create_ai_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_ticket_interrupt.py

源码：[tests/service/test_ticket_interrupt.py](../../../tests/service/test_ticket_interrupt.py)

针对 工单中断提取 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_extract_ticket_interrupt（函数/方法）

位置：[test_ticket_interrupt.py 第 7 行](../../../tests/service/test_ticket_interrupt.py#L7)。

```python
def test_extract_ticket_interrupt():
```

构造合法单工单中断，检查工具名、中断 ID 和参数准确提取。

**关键调用导航**：`_extract_ticket_interrupt`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_extract_ticket_interrupt_ignores_other_interrupts（函数/方法）

位置：[test_ticket_interrupt.py 第 21 行](../../../tests/service/test_ticket_interrupt.py#L21)。

```python
def test_extract_ticket_interrupt_ignores_other_interrupts():
```

普通文本中断或其他工具请求应返回 None，不误当作工单确认。

**关键调用导航**：`_extract_ticket_interrupt`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_extract_ticket_interrupt_rejects_multiple_actions（函数/方法）

位置：[test_ticket_interrupt.py 第 29 行](../../../tests/service/test_ticket_interrupt.py#L29)。

```python
def test_extract_ticket_interrupt_rejects_multiple_actions():
```

同一确认中存在多个动作时要求抛 ValueError，明确当前只支持单动作提取。

**关键调用导航**：`_extract_ticket_interrupt`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_utils.py

源码：[tests/service/test_utils.py](../../../tests/service/test_utils.py)

针对 消息转换 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_messages_from_langchain（函数/方法）

位置：[test_utils.py 第 6 行](../../../tests/service/test_utils.py#L6)。

```python
def test_messages_from_langchain() -> None:
```

验证用户、AI 和工具消息的角色/内容转换及工具关联 ID，系统消息应因不支持而报错。

**关键调用导航**：`langchain_to_chat_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_message_run_id_usage（函数/方法）

位置：[test_utils.py 第 30 行](../../../tests/service/test_utils.py#L30)。

```python
def test_message_run_id_usage() -> None:
```

检查服务消息可携带后续附加的运行 ID，支持反馈关联。

**关键调用导航**：`langchain_to_chat_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_messages_tool_calls（函数/方法）

位置：[test_utils.py 第 38 行](../../../tests/service/test_utils.py#L38)。

```python
def test_messages_tool_calls() -> None:
```

检查 AI 消息的工具调用 ID、名称与参数在转换后保持完整。

**关键调用导航**：`langchain_to_chat_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
