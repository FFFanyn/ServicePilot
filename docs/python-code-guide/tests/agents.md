# tests/agents：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

注册表、延迟初始化和 GitHub MCP 示例的测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [test_agent_loading.py](../../../tests/agents/test_agent_loading.py) | 针对 注册表取图/加载 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 7 |
| [test_github_mcp_agent.py](../../../tests/agents/test_github_mcp_agent.py) | 针对 MCP 初始化与降级 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 7 |
| [test_lazy_agent.py](../../../tests/agents/test_lazy_agent.py) | 针对 延迟图状态约束 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 8 |

## 阅读时先掌握的关系

测试分别覆盖注册表派发、抽象基类约束和 MCP 示例降级，通常构造假图或假模型。临时注册的测试 Agent 不表示正式注册表包含它们。

## test_agent_loading.py

源码：[tests/agents/test_agent_loading.py](../../../tests/agents/test_agent_loading.py)

针对 注册表取图/加载 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### TestAgentLoading（类）

位置：[test_agent_loading.py 第 11 行](../../../tests/agents/test_agent_loading.py#L11)。

```python
class TestAgentLoading:
```

注册表与延迟图访问的测试集合，通过临时注册项隔离静态和动态智能体。

**本类方法**：`test_load_agent_static_agent`、`test_load_agent_lazy_agent`、`test_load_agent_nonexistent`、`test_get_agent_static_agent`、`test_get_agent_lazy_agent_not_loaded`、`test_get_agent_lazy_agent_loaded`、`test_get_agent_nonexistent`，逐项见后文。

### TestAgentLoading.test_load_agent_static_agent（函数/方法）

位置：[test_agent_loading.py 第 15 行](../../../tests/agents/test_agent_loading.py#L15)。

```python
async def test_load_agent_static_agent(self):
```

注册静态图并调用加载入口，检查静态图不会被当作延迟对象调用 load。

**关键调用导航**：`load_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_load_agent_lazy_agent（函数/方法）

位置：[test_agent_loading.py 第 23 行](../../../tests/agents/test_agent_loading.py#L23)。

```python
async def test_load_agent_lazy_agent(self):
```

注册延迟对象，验证异步 load 被调用。

**关键调用导航**：`load_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_load_agent_nonexistent（函数/方法）

位置：[test_agent_loading.py 第 35 行](../../../tests/agents/test_agent_loading.py#L35)。

```python
async def test_load_agent_nonexistent(self):
```

未知注册键加载时应抛 KeyError。

**关键调用导航**：`load_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_get_agent_static_agent（函数/方法）

位置：[test_agent_loading.py 第 40 行](../../../tests/agents/test_agent_loading.py#L40)。

```python
def test_get_agent_static_agent(self):
```

检查静态图通过 get_agent 原样返回。

**关键调用导航**：`get_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_get_agent_lazy_agent_not_loaded（函数/方法）

位置：[test_agent_loading.py 第 46 行](../../../tests/agents/test_agent_loading.py#L46)。

```python
def test_get_agent_lazy_agent_not_loaded(self):
```

检查延迟对象未加载时取图抛 RuntimeError，而非自动加载。

**关键调用导航**：`get_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_get_agent_lazy_agent_loaded（函数/方法）

位置：[test_agent_loading.py 第 57 行](../../../tests/agents/test_agent_loading.py#L57)。

```python
def test_get_agent_lazy_agent_loaded(self):
```

已加载延迟对象应返回其 get_graph 结果。

**关键调用导航**：`get_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestAgentLoading.test_get_agent_nonexistent（函数/方法）

位置：[test_agent_loading.py 第 70 行](../../../tests/agents/test_agent_loading.py#L70)。

```python
def test_get_agent_nonexistent(self):
```

未知注册键取图应抛 KeyError。

**关键调用导航**：`get_agent`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_github_mcp_agent.py

源码：[tests/agents/test_github_mcp_agent.py](../../../tests/agents/test_github_mcp_agent.py)

针对 MCP 初始化与降级 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### TestGitHubMCPAgent（类）

位置：[test_github_mcp_agent.py 第 11 行](../../../tests/agents/test_github_mcp_agent.py#L11)。

```python
class TestGitHubMCPAgent:
```

覆盖 MCP 示例初始化、凭据分支、连接失败降级与取图约束。

**本类方法**：`test_initialization`、`test_load_without_github_pat`、`test_load_with_github_pat`、`test_load_with_mcp_error`、`test_create_graph`、`test_get_graph_not_loaded`、`test_get_graph_loaded`，逐项见后文。

### TestGitHubMCPAgent.test_initialization（函数/方法）

位置：[test_github_mcp_agent.py 第 14 行](../../../tests/agents/test_github_mcp_agent.py#L14)。

```python
def test_initialization(self):
```

检查初始未加载、工具为空且客户端为空。

### TestGitHubMCPAgent.test_load_without_github_pat（函数/方法）

位置：[test_github_mcp_agent.py 第 22 行](../../../tests/agents/test_github_mcp_agent.py#L22)。

```python
async def test_load_without_github_pat(self):
```

无凭据时应成功构造无工具图，不建立 MCP 客户端。

**关键调用导航**：`agent.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestGitHubMCPAgent.test_load_with_github_pat（函数/方法）

位置：[test_github_mcp_agent.py 第 35 行](../../../tests/agents/test_github_mcp_agent.py#L35)。

```python
async def test_load_with_github_pat(self):
```

模拟远端工具加载，检查客户端、工具列表和图成功保存且加载标记为真。

**关键调用导航**：`agent.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestGitHubMCPAgent.test_load_with_mcp_error（函数/方法）

位置：[test_github_mcp_agent.py 第 70 行](../../../tests/agents/test_github_mcp_agent.py#L70)。

```python
async def test_load_with_mcp_error(self):
```

模拟 MCP 异常，检查工具/客户端被清空，但仍构造可用空工具图。

**关键调用导航**：`agent.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestGitHubMCPAgent.test_create_graph（函数/方法）

位置：[test_github_mcp_agent.py 第 94 行](../../../tests/agents/test_github_mcp_agent.py#L94)。

```python
def test_create_graph(self):
```

替换模型和 create_agent，检查使用当前工具及配置返回图对象。

**关键调用导航**：`agent._create_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestGitHubMCPAgent.test_get_graph_not_loaded（函数/方法）

位置：[test_github_mcp_agent.py 第 118 行](../../../tests/agents/test_github_mcp_agent.py#L118)。

```python
def test_get_graph_not_loaded(self):
```

未加载时取图要求 RuntimeError。

**关键调用导航**：`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestGitHubMCPAgent.test_get_graph_loaded（函数/方法）

位置：[test_github_mcp_agent.py 第 125 行](../../../tests/agents/test_github_mcp_agent.py#L125)。

```python
def test_get_graph_loaded(self):
```

加载后取图应与保存的图为同一对象。

**关键调用导航**：`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_lazy_agent.py

源码：[tests/agents/test_lazy_agent.py](../../../tests/agents/test_lazy_agent.py)

针对 延迟图状态约束 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### LazyLoadingAgentFixture（类）

位置：[test_lazy_agent.py 第 10 行](../../../tests/agents/test_lazy_agent.py#L10)。

```python
class LazyLoadingAgentFixture(LazyLoadingAgent):
```

用于测试抽象基类的具体实现，采用假图以隔离模型依赖。

**本类方法**：`__init__`、`load`、`_create_graph`，逐项见后文。

### LazyLoadingAgentFixture.__init__（函数/方法）

位置：[test_lazy_agent.py 第 13 行](../../../tests/agents/test_lazy_agent.py#L13)。

```python
def __init__(self):
```

调用基类构造器，建立未加载状态。

**关键调用导航**：`__init__`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### LazyLoadingAgentFixture.load（函数/方法）

位置：[test_lazy_agent.py 第 16 行](../../../tests/agents/test_lazy_agent.py#L16)。

```python
async def load(self) -> None:
```

创建假图并标记已加载，模拟正常异步初始化。

### LazyLoadingAgentFixture._create_graph（函数/方法）

位置：[test_lazy_agent.py 第 20 行](../../../tests/agents/test_lazy_agent.py#L20)。

```python
def _create_graph(self):
```

构造并返回 Mock 图，供 load 使用。

### TestLazyLoadingAgentBase（类）

位置：[test_lazy_agent.py 第 27 行](../../../tests/agents/test_lazy_agent.py#L27)。

```python
class TestLazyLoadingAgentBase:
```

延迟加载生命周期及错误状态的测试集合。

**本类方法**：`test_initialization`、`test_load`、`test_get_graph_before_load`、`test_get_graph_after_load`、`test_get_graph_no_graph_created`，逐项见后文。

### TestLazyLoadingAgentBase.test_initialization（函数/方法）

位置：[test_lazy_agent.py 第 30 行](../../../tests/agents/test_lazy_agent.py#L30)。

```python
def test_initialization(self):
```

检查初始加载标记为假且图为空。

### TestLazyLoadingAgentBase.test_load（函数/方法）

位置：[test_lazy_agent.py 第 37 行](../../../tests/agents/test_lazy_agent.py#L37)。

```python
async def test_load(self):
```

调用子类加载实现后检查已加载。

**关键调用导航**：`agent.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestLazyLoadingAgentBase.test_get_graph_before_load（函数/方法）

位置：[test_lazy_agent.py 第 43 行](../../../tests/agents/test_lazy_agent.py#L43)。

```python
def test_get_graph_before_load(self):
```

加载前取图应被拒绝。

**关键调用导航**：`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestLazyLoadingAgentBase.test_get_graph_after_load（函数/方法）

位置：[test_lazy_agent.py 第 49 行](../../../tests/agents/test_lazy_agent.py#L49)。

```python
def test_get_graph_after_load(self):
```

正常加载后取图应返回非空图。

**关键调用导航**：`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### TestLazyLoadingAgentBase.test_get_graph_no_graph_created（函数/方法）

位置：[test_lazy_agent.py 第 58 行](../../../tests/agents/test_lazy_agent.py#L58)。

```python
def test_get_graph_no_graph_created(self):
```

即使加载标记为真，图仍为空也应抛错，检查半初始化状态保护。

**关键调用导航**：`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
