# src/schema：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

服务请求、响应、模型枚举和任务进度的数据契约。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/schema/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [models.py](../../../src/schema/models.py) | 通用提供方与模型枚举，以及汇总这些枚举的 AllModelEnum 类型别名；文件本身不请求模型。 | 0 |
| [schema.py](../../../src/schema/schema.py) | 服务与客户端共享的数据契约，定义请求、消息、元数据、反馈和历史结构及终端打印辅助方法。 | 2 |
| [task_data.py](../../../src/schema/task_data.py) | 后台任务进度模型与 Streamlit 状态聚合面板。 | 4 |

## 阅读时先掌握的关系

Pydantic 模型描述服务协议，不负责执行业务。模型字段的 defaults、Literal 和枚举限制决定哪些请求可以通过验证，service 与 client 均复用这些定义。

TaskData 的 run_id 是后台任务实例标识，用于关联进度更新；ChatMessage.run_id 是图运行与评价关联标识，应按各自上下文理解。TaskDataStatus 引入 Streamlit UI，其他数据契约通常不应主动触发界面。

## __init__.py

源码：[src/schema/__init__.py](../../../src/schema/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = [
    "AgentInfo",
    "AllModelEnum",
    "UserInput",
    "ChatMessage",
    "ServiceMetadata",
    "StreamInput",
    "Feedback",
    "FeedbackResponse",
    "ChatHistoryInput",
    "ChatHistory",
]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## models.py

源码：[src/schema/models.py](../../../src/schema/models.py)

通用提供方与模型枚举，以及汇总这些枚举的 AllModelEnum 类型别名；文件本身不请求模型。

**类型别名**：`AllModelEnum` 是各提供方枚举的联合类型，供请求校验与模型工厂共用，不是运行时函数。

### Provider（类）

位置：[models.py 第 4 行](../../../src/schema/models.py#L4)。

```python
class Provider(StrEnum):
```

通用模型提供方标识枚举，供设置初始化识别启用渠道。

**字段或枚举定义摘录**：

```python
    OPENAI = auto()
    OPENAI_COMPATIBLE = auto()
    AZURE_OPENAI = auto()
    DEEPSEEK = auto()
    ANTHROPIC = auto()
    GOOGLE = auto()
    VERTEXAI = auto()
    GROQ = auto()
    AWS = auto()
    OLLAMA = auto()
    OPENROUTER = auto()
```

### OpenAIModelName（类）

位置：[models.py 第 18 行](../../../src/schema/models.py#L18)。

```python
class OpenAIModelName(StrEnum):
```

定义 OpenAI 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    GPT_5_NANO = "gpt-5-nano"
    GPT_5_MINI = "gpt-5-mini"
    GPT_5_1 = "gpt-5.1"
```

### AzureOpenAIModelName（类）

位置：[models.py 第 26 行](../../../src/schema/models.py#L26)。

```python
class AzureOpenAIModelName(StrEnum):
```

定义 Azure OpenAI 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    AZURE_GPT_4O = "azure-gpt-4o"
    AZURE_GPT_4O_MINI = "azure-gpt-4o-mini"
```

### DeepseekModelName（类）

位置：[models.py 第 33 行](../../../src/schema/models.py#L33)。

```python
class DeepseekModelName(StrEnum):
```

定义 DeepSeek 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    DEEPSEEK_CHAT = "deepseek-chat"
```

### AnthropicModelName（类）

位置：[models.py 第 39 行](../../../src/schema/models.py#L39)。

```python
class AnthropicModelName(StrEnum):
```

定义 Anthropic 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    HAIKU_45 = "claude-haiku-4-5"
    SONNET_45 = "claude-sonnet-4-5"
```

### GoogleModelName（类）

位置：[models.py 第 46 行](../../../src/schema/models.py#L46)。

```python
class GoogleModelName(StrEnum):
```

定义 Google 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    GEMINI_15_PRO = "gemini-1.5-pro"
    GEMINI_20_FLASH = "gemini-2.0-flash"
    GEMINI_20_FLASH_LITE = "gemini-2.0-flash-lite"
    GEMINI_25_FLASH = "gemini-2.5-flash"
    GEMINI_25_PRO = "gemini-2.5-pro"
    GEMINI_30_PRO = "gemini-3-pro-preview"
```

### VertexAIModelName（类）

位置：[models.py 第 57 行](../../../src/schema/models.py#L57)。

```python
class VertexAIModelName(StrEnum):
```

定义 Vertex AI 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    GEMINI_15_PRO = "gemini-1.5-pro"
    GEMINI_20_FLASH = "gemini-2.0-flash"
    GEMINI_20_FLASH_LITE = "models/gemini-2.0-flash-lite"
    GEMINI_25_FLASH = "models/gemini-2.5-flash"
    GEMINI_25_PRO = "gemini-2.5-pro"
    GEMINI_30_PRO = "gemini-3-pro-preview"
```

### GroqModelName（类）

位置：[models.py 第 68 行](../../../src/schema/models.py#L68)。

```python
class GroqModelName(StrEnum):
```

定义 Groq 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    LLAMA_31_8B = "llama-3.1-8b"
    LLAMA_33_70B = "llama-3.3-70b"
    GPT_OSS_SAFEGUARD_20B = "openai/gpt-oss-safeguard-20b"
```

### AWSModelName（类）

位置：[models.py 第 77 行](../../../src/schema/models.py#L77)。

```python
class AWSModelName(StrEnum):
```

定义 AWS Bedrock 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    BEDROCK_HAIKU = "bedrock-3.5-haiku"
    BEDROCK_SONNET = "bedrock-3.5-sonnet"
```

### OllamaModelName（类）

位置：[models.py 第 84 行](../../../src/schema/models.py#L84)。

```python
class OllamaModelName(StrEnum):
```

定义 Ollama 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    OLLAMA_GENERIC = "ollama"
```

### OpenRouterModelName（类）

位置：[models.py 第 90 行](../../../src/schema/models.py#L90)。

```python
class OpenRouterModelName(StrEnum):
```

定义 OpenRouter 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    GEMINI_25_FLASH = "google/gemini-2.5-flash"
```

### OpenAICompatibleName（类）

位置：[models.py 第 96 行](../../../src/schema/models.py#L96)。

```python
class OpenAICompatibleName(StrEnum):
```

定义 OpenAI 兼容接口 的服务层模型标识；这些是可配置选项，与专用客服模型固定名称应分别理解。枚举成员和值见下方源码字段摘录。

**字段或枚举定义摘录**：

```python
    OPENAI_COMPATIBLE = "openai-compatible"
```

## schema.py

源码：[src/schema/schema.py](../../../src/schema/schema.py)

服务与客户端共享的数据契约，定义请求、消息、元数据、反馈和历史结构及终端打印辅助方法。

### AgentInfo（类）

位置：[schema.py 第 9 行](../../../src/schema/schema.py#L9)。

```python
class AgentInfo(BaseModel):
```

描述一个可用智能体的注册键与说明，用于服务发现。

**字段或枚举定义摘录**：

```python
    key: str = Field(
        description="Agent key.",
        examples=["research-assistant"],
    )
    description: str = Field(
        description="Description of the agent.",
        examples=["A research assistant for generating research papers."],
    )
```

### ServiceMetadata（类）

位置：[schema.py 第 22 行](../../../src/schema/schema.py#L22)。

```python
class ServiceMetadata(BaseModel):
```

/info 响应契约，包含智能体列表、模型列表及默认值，客户端据此创建设置控件。

**字段或枚举定义摘录**：

```python
    agents: list[AgentInfo] = Field(
        description="List of available agents.",
    )
    models: list[AllModelEnum] = Field(
        description="List of available LLMs.",
    )
    default_agent: str = Field(
        description="Default agent used when none is specified.",
        examples=["research-assistant"],
    )
    default_model: AllModelEnum = Field(
        description="Default model used when none is specified.",
    )
```

### UserInput（类）

位置：[schema.py 第 40 行](../../../src/schema/schema.py#L40)。

```python
class UserInput(BaseModel):
```

非流式请求契约：必填 message，可选 model/thread_id/user_id 及扩展 agent_config；标识用于状态区分，不等同于身份认证。

**字段或枚举定义摘录**：

```python
    message: str = Field(
        description="User input to the agent.",
        examples=["What is the weather in Tokyo?"],
    )
    model: SerializeAsAny[AllModelEnum] | None = Field(
        title="Model",
        description="LLM Model to use for the agent. Defaults to the default model set in the settings of the service.",
        default=None,
        examples=[OpenAIModelName.GPT_5_NANO, AnthropicModelName.HAIKU_45],
    )
    thread_id: str | None = Field(
        description="Thread ID to persist and continue a multi-turn conversation.",
        default=None,
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
    user_id: str | None = Field(
        description="User ID to persist and continue a conversation across multiple threads.",
        default=None,
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
    agent_config: dict[str, Any] = Field(
        description="Additional configuration to pass through to the agent",
        default={},
        examples=[{"spicy_level": 0.8}],
    )
```

### StreamInput（类）

位置：[schema.py 第 70 行](../../../src/schema/schema.py#L70)。

```python
class StreamInput(UserInput):
```

继承 UserInput，额外提供默认 True 的 stream_tokens 开关，只控制是否输出 token，不取消完整消息事件。

**字段或枚举定义摘录**：

```python
    stream_tokens: bool = Field(
        description="Whether to stream LLM tokens to the client.",
        default=True,
    )
```

### ToolCall（类）

位置：[schema.py 第 79 行](../../../src/schema/schema.py#L79)。

```python
class ToolCall(TypedDict):
```

TypedDict 结构，描述工具名称、参数、调用 ID 和可选 type；用于 ChatMessage 中保存模型工具请求。

**字段或枚举定义摘录**：

```python
    name: str
    args: dict[str, Any]
    id: str | None
    type: NotRequired[Literal["tool_call"]]
```

### ChatMessage（类）

位置：[schema.py 第 91 行](../../../src/schema/schema.py#L91)。

```python
class ChatMessage(BaseModel):
```

统一传输消息契约，限定 human/ai/tool/custom 四类，保存正文、工具调用、对应调用 ID、运行 ID、元数据和自定义数据。

**字段或枚举定义摘录**：

```python
    type: Literal["human", "ai", "tool", "custom"] = Field(
        description="Role of the message.",
        examples=["human", "ai", "tool", "custom"],
    )
    content: str = Field(
        description="Content of the message.",
        examples=["Hello, world!"],
    )
    tool_calls: list[ToolCall] = Field(
        description="Tool calls in the message.",
        default=[],
    )
    tool_call_id: str | None = Field(
        description="Tool call that this message is responding to.",
        default=None,
        examples=["call_Jja7J89XsjrOLA5r!MEOW!SL"],
    )
    run_id: str | None = Field(
        description="Run ID of the message.",
        default=None,
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
    response_metadata: dict[str, Any] = Field(
        description="Response metadata. For example: response headers, logprobs, token counts.",
        default={},
    )
    custom_data: dict[str, Any] = Field(
        description="Custom message data.",
        default={},
    )
```

**本类方法**：`pretty_repr`、`pretty_print`，逐项见后文。

### ChatMessage.pretty_repr（函数/方法）

位置：[schema.py 第 125 行](../../../src/schema/schema.py#L125)。

```python
def pretty_repr(self) -> str:
```

按消息类型生成带等号分隔标题的终端文本，正文接在标题后；返回字符串而不打印。

### ChatMessage.pretty_print（函数/方法）

位置：[schema.py 第 135 行](../../../src/schema/schema.py#L135)。

```python
def pretty_print(self) -> None:
```

调用 pretty_repr 并打印，供命令行示例使用。

**关键调用导航**：`self.pretty_repr`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### Feedback（类）

位置：[schema.py 第 139 行](../../../src/schema/schema.py#L139)。

```python
class Feedback(BaseModel):  # type: ignore[no-redef]
```

评价请求，包含 run_id、评价键、浮点分数和透传参数；交给服务调用 LangSmith。

**字段或枚举定义摘录**：

```python
    run_id: str = Field(
        description="Run ID to record feedback for.",
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
    key: str = Field(
        description="Feedback key.",
        examples=["human-feedback-stars"],
    )
    score: float = Field(
        description="Feedback score.",
        examples=[0.8],
    )
    kwargs: dict[str, Any] = Field(
        description="Additional feedback kwargs, passed to LangSmith.",
        default={},
        examples=[{"comment": "In-line human feedback"}],
    )
```

### FeedbackResponse（类）

位置：[schema.py 第 161 行](../../../src/schema/schema.py#L161)。

```python
class FeedbackResponse(BaseModel):
```

成功反馈响应模型，status 固定为 success。

**字段或枚举定义摘录**：

```python
    status: Literal["success"] = "success"
```

### ChatHistoryInput（类）

位置：[schema.py 第 165 行](../../../src/schema/schema.py#L165)。

```python
class ChatHistoryInput(BaseModel):
```

历史查询请求，只包含必填会话 thread_id。

**字段或枚举定义摘录**：

```python
    thread_id: str = Field(
        description="Thread ID to persist and continue a multi-turn conversation.",
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
```

### ChatHistory（类）

位置：[schema.py 第 174 行](../../../src/schema/schema.py#L174)。

```python
class ChatHistory(BaseModel):
```

历史查询响应，保存统一 ChatMessage 列表。

**字段或枚举定义摘录**：

```python
    messages: list[ChatMessage]
```

## task_data.py

源码：[src/schema/task_data.py](../../../src/schema/task_data.py)

后台任务进度模型与 Streamlit 状态聚合面板。

### TaskData（类）

位置：[task_data.py 第 6 行](../../../src/schema/task_data.py#L6)。

```python
class TaskData(BaseModel):
```

后台任务进度载荷，包括名称、任务运行 ID、new/running/complete 状态、success/error 结果和任意附加数据。

**字段或枚举定义摘录**：

```python
    name: str | None = Field(
        description="Name of the task.", default=None, examples=["Check input safety"]
    )
    run_id: str = Field(
        description="ID of the task run to pair state updates to.",
        default="",
        examples=["847c6285-8fc9-4560-a83f-4e6285809254"],
    )
    state: Literal["new", "running", "complete"] | None = Field(
        description="Current state of given task instance.",
        default=None,
        examples=["running"],
    )
    result: Literal["success", "error"] | None = Field(
        description="Result of given task instance.",
        default=None,
        examples=["running"],
    )
    data: dict[str, Any] = Field(
        description="Additional data generated by the task.",
        default={},
    )
```

**本类方法**：`completed`、`completed_with_error`，逐项见后文。

### TaskData.completed（函数/方法）

位置：[task_data.py 第 30 行](../../../src/schema/task_data.py#L30)。

```python
def completed(self) -> bool:
```

判断 state 是否精确等于 complete，返回布尔值。

### TaskData.completed_with_error（函数/方法）

位置：[task_data.py 第 33 行](../../../src/schema/task_data.py#L33)。

```python
def completed_with_error(self) -> bool:
```

只有任务已完成且 result=error 时返回 True，用于计算整个状态面板的失败状态。

### TaskDataStatus（类）

位置：[task_data.py 第 37 行](../../../src/schema/task_data.py#L37)。

```python
class TaskDataStatus:
```

在 Streamlit 中保存各任务最新状态并汇总展示的管理器。

**本类方法**：`__init__`、`add_and_draw_task_data`，逐项见后文。

### TaskDataStatus.__init__（函数/方法）

位置：[task_data.py 第 38 行](../../../src/schema/task_data.py#L38)。

```python
def __init__(self) -> None:
```

创建 st.status 容器和按运行 ID 索引的最新任务字典。

### TaskDataStatus.add_and_draw_task_data（函数/方法）

位置：[task_data.py 第 44 行](../../../src/schema/task_data.py#L44)。

```python
def add_and_draw_task_data(self, task_data: TaskData) -> None:
```

追加当前事件文字与数据，更新对应任务；全部完成则面板结束，且任一任务失败时标 error，否则 complete；仍有未完成任务则标 running。

**参数理解**：

- `task_data`：一次任务进度事件。

**关键调用导航**：`entry.completed`、`entry.completed_with_error`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
