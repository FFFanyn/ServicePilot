# src/agents/github_mcp_agent：Python 源码详解

[返回总索引](../../README.md)

## 本目录负责什么

通过 MCP 拉取 GitHub 工具的示例智能体，当前未注册到客服服务。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [github_mcp_agent.py](../../../../src/agents/github_mcp_agent/github_mcp_agent.py) | GitHub MCP 示例，异步读取远端工具再构造图，连接失败可退化为空工具模型。 | 3 |

## 阅读时先掌握的关系

没有 PAT 或 MCP 加载失败时仍可生成无工具模型图，这是本示例的降级策略；当前客服 DeepSeek 加载失败不会使用这套降级。

此智能体未放进当前 agents 注册表；文件中的能力提示不是对外接口已启用的证明。

## github_mcp_agent.py

源码：[src/agents/github_mcp_agent/github_mcp_agent.py](../../../../src/agents/github_mcp_agent/github_mcp_agent.py)

GitHub MCP 示例，异步读取远端工具再构造图，连接失败可退化为空工具模型。

### GitHubMCPAgent（类）

位置：[github_mcp_agent.py 第 43 行](../../../../src/agents/github_mcp_agent/github_mcp_agent.py#L43)。

```python
class GitHubMCPAgent(LazyLoadingAgent):
```

延迟初始化的 MCP 示例，保存远端工具、MCP 客户端和编译图。

**本类方法**：`__init__`、`load`、`_create_graph`，逐项见后文。

### GitHubMCPAgent.__init__（函数/方法）

位置：[github_mcp_agent.py 第 46 行](../../../../src/agents/github_mcp_agent/github_mcp_agent.py#L46)。

```python
def __init__(self) -> None:
```

先初始化加载状态，再建立空工具列表和空 MCP 客户端引用。

**关键调用导航**：`__init__`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### GitHubMCPAgent.load（函数/方法）

位置：[github_mcp_agent.py 第 51 行](../../../../src/agents/github_mcp_agent/github_mcp_agent.py#L51)。

```python
async def load(self) -> None:
```

无 GITHUB_PAT 时使用空工具创建图；有凭据则以 Bearer 头连接 streamable_http MCP 服务并拉取工具。连接失败记录日志、清空客户端和工具后仍建图，最后设为已加载。

**关键调用导航**：`self._create_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### GitHubMCPAgent._create_graph（函数/方法）

位置：[github_mcp_agent.py 第 89 行](../../../../src/agents/github_mcp_agent/github_mcp_agent.py#L89)。

```python
def _create_graph(self) -> CompiledStateGraph:
```

从通用模型工厂取默认模型，用已加载的 MCP 工具与 GitHub 系统提示创建 Agent 图；本函数不负责建立 MCP 连接。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
