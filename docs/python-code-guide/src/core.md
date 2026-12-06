# src/core：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

运行配置和通用模型工厂。客服专用模型另由 agents/customer_support_agent.py 构造。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/core/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [llm.py](../../../src/core/llm.py) | 通用多提供方模型工厂，缓存已构造模型；客服专用 ChatDeepSeek 路径在 agents 内单独实现。 | 1 |
| [settings.py](../../../src/core/settings.py) | Pydantic 配置模型与进程级实例，统一环境读取、提供方可用性和默认模型推导。 | 5 |

## 阅读时先掌握的关系

settings = Settings() 在导入时执行，会读取 .env 并推导默认模型；导入模块不是完全无副作用的动作。DEFAULT_MODEL 和 AVAILABLE_MODELS 管的是通用模型工厂。

客服专用入口直接构造 ChatDeepSeek(deepseek-flash)，要求 DEEPSEEK_API_KEY；通用工厂的 DeepSeek 分支则是 ChatOpenAI 兼容客户端。两条路径应分别阅读。

get_model 使用进程内 cache。构造后再改环境变量不会自动刷新既有 settings 或缓存模型，测试若修改这类状态应考虑清缓存与实例重建。

## __init__.py

源码：[src/core/__init__.py](../../../src/core/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = ["settings", "get_model"]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## llm.py

源码：[src/core/llm.py](../../../src/core/llm.py)

通用多提供方模型工厂，缓存已构造模型；客服专用 ChatDeepSeek 路径在 agents 内单独实现。

### get_model（函数/方法）

位置：[llm.py 第 55 行](../../../src/core/llm.py#L55)。

```python
def get_model(model_name: AllModelEnum, /) -> ModelT:
```

按模型枚举所属提供方构造 LangChain 模型，配置流式、温度、端点和密钥；对兼容接口、Azure 做必要配置检查，未知枚举抛 ValueError。以 cache 按模型参数复用实例。这里 DeepSeek 分支使用 ChatOpenAI 兼容客户端，与客服专用 ChatDeepSeek/固定 deepseek-flash 的构造路径不同。

**参数理解**：

- `model_name`：模型枚举或向量模型名称。

## settings.py

源码：[src/core/settings.py](../../../src/core/settings.py)

Pydantic 配置模型与进程级实例，统一环境读取、提供方可用性和默认模型推导。

### DatabaseType（类）

位置：[settings.py 第 33 行](../../../src/core/settings.py#L33)。

```python
class DatabaseType(StrEnum):
```

检查点后端枚举：sqlite、postgres、mongo；不包含业务订单的 mysql 开关。

**字段或枚举定义摘录**：

```python
    SQLITE = "sqlite"
    POSTGRES = "postgres"
    MONGO = "mongo"
```

### LogLevel（类）

位置：[settings.py 第 39 行](../../../src/core/settings.py#L39)。

```python
class LogLevel(StrEnum):
```

日志级别枚举，用于环境变量校验和日志初始化。

**字段或枚举定义摘录**：

```python
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
```

**本类方法**：`to_logging_level`，逐项见后文。

### LogLevel.to_logging_level（函数/方法）

位置：[settings.py 第 46 行](../../../src/core/settings.py#L46)。

```python
def to_logging_level(self) -> int:
```

把字符串枚举映射到 Python logging 对应的整数级别，启动日志系统时使用。

### check_str_is_http（函数/方法）

位置：[settings.py 第 60 行](../../../src/core/settings.py#L60)。

```python
def check_str_is_http(x: str) -> str:
```

用 Pydantic TypeAdapter(HttpUrl) 验证并规范化 HTTP/HTTPS URL，非法地址抛验证异常。

**参数理解**：

- `x`：待验证的 HTTP 地址。

### Settings（类）

位置：[settings.py 第 65 行](../../../src/core/settings.py#L65)。

```python
class Settings(BaseSettings):
```

集中声明服务、模型凭据、跟踪与检查点存储设置；通过 BaseSettings 读取环境与 .env，忽略空值及额外字段，敏感键使用 SecretStr。模块末尾实例化 settings，导入即触发校验。

**字段或枚举定义摘录**：

```python
    model_config = SettingsConfigDict(
        env_file=find_dotenv(),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        validate_default=False,
    )
    MODE: str | None = None
    HOST: str = "0.0.0.0"
    PORT: int = 8080
    GRACEFUL_SHUTDOWN_TIMEOUT: int = 30
    LOG_LEVEL: LogLevel = LogLevel.WARNING
    AUTH_SECRET: SecretStr | None = None
    OPENAI_API_KEY: SecretStr | None = None
    DEEPSEEK_API_KEY: SecretStr | None = None
    ANTHROPIC_API_KEY: SecretStr | None = None
    GOOGLE_API_KEY: SecretStr | None = None
    GOOGLE_APPLICATION_CREDENTIALS: SecretStr | None = None
    GROQ_API_KEY: SecretStr | None = None
    USE_AWS_BEDROCK: bool = False
    OLLAMA_MODEL: str | None = None
    OLLAMA_BASE_URL: str | None = None
    OPENROUTER_API_KEY: str | None = None
    DASHSCOPE_API_KEY: SecretStr | None = None
    DASHSCOPE_BASE_URL: str | None = None
    DASHSCOPE_MODEL: str | None = None
    DEFAULT_MODEL: AllModelEnum | None = None  # type: ignore[assignment]
    AVAILABLE_MODELS: set[AllModelEnum] = set()  # type: ignore[assignment]
    COMPATIBLE_MODEL: str | None = None
    COMPATIBLE_API_KEY: SecretStr | None = None
    COMPATIBLE_BASE_URL: str | None = None
    OPENWEATHERMAP_API_KEY: SecretStr | None = None
    GITHUB_PAT: SecretStr | None = None
    MCP_GITHUB_SERVER_URL: str = "https://api.githubcopilot.com/mcp/"
    LANGCHAIN_TRACING_V2: bool = False
    LANGCHAIN_PROJECT: str = "default"
    LANGCHAIN_ENDPOINT: Annotated[str, BeforeValidator(check_str_is_http)] = (
        "https://api.smith.langchain.com"
    )
    LANGCHAIN_API_KEY: SecretStr | None = None
    LANGFUSE_TRACING: bool = False
    LANGFUSE_HOST: Annotated[str, BeforeValidator(check_str_is_http)] = "https://cloud.langfuse.com"
    LANGFUSE_PUBLIC_KEY: SecretStr | None = None
    LANGFUSE_SECRET_KEY: SecretStr | None = None
    DATABASE_TYPE: DatabaseType = (
        DatabaseType.SQLITE
    )  # Options: DatabaseType.SQLITE or DatabaseType.POSTGRES
    SQLITE_DB_PATH: str = "checkpoints.db"
    POSTGRES_USER: str | None = None
    POSTGRES_PASSWORD: SecretStr | None = None
    POSTGRES_HOST: str | None = None
    POSTGRES_PORT: int | None = None
    POSTGRES_DB: str | None = None
    POSTGRES_APPLICATION_NAME: str = "agent-service-toolkit"
    POSTGRES_MIN_CONNECTIONS_PER_POOL: int = 1
    POSTGRES_MAX_CONNECTIONS_PER_POOL: int = 1
    MONGO_HOST: str | None = None
    MONGO_PORT: int | None = None
    MONGO_DB: str | None = None
    MONGO_USER: str | None = None
    MONGO_PASSWORD: SecretStr | None = None
    MONGO_AUTH_SOURCE: str | None = None
    MONGO_TLS: bool = False  # opt-in TLS for MongoDB; set to True for production/Atlas
    AZURE_OPENAI_API_KEY: SecretStr | None = None
    AZURE_OPENAI_ENDPOINT: str | None = None
    AZURE_OPENAI_API_VERSION: str = "2024-02-15-preview"
    AZURE_OPENAI_DEPLOYMENT_MAP: dict[str, str] = Field(
        default_factory=dict, description="Map of model names to Azure deployment IDs"
    )
```

**本类方法**：`model_post_init`、`BASE_URL`、`is_dev`，逐项见后文。

### Settings.model_post_init（函数/方法）

位置：[settings.py 第 158 行](../../../src/core/settings.py#L158)。

```python
def model_post_init(self, __context: Any) -> None:
```

根据已启用的提供方填写 AVAILABLE_MODELS；未显式指定默认值时按字典遍历顺序设置 DEFAULT_MODEL。没有任何可用提供方则报错，Azure 额外检查端点与必要部署映射。这是通用模型设置，不会替代客服专用 DeepSeek 密钥要求。

**参数理解**：

- `__context`：Pydantic 模型初始化上下文。

### Settings.BASE_URL（函数/方法）

位置：[settings.py 第 249 行](../../../src/core/settings.py#L249)。

```python
def BASE_URL(self) -> str:
```

将 HOST 和 PORT 拼成 http://主机:端口，作为计算字段提供给客户端演示等代码。

### Settings.is_dev（函数/方法）

位置：[settings.py 第 252 行](../../../src/core/settings.py#L252)。

```python
def is_dev(self) -> bool:
```

仅当 MODE 精确等于 dev 时返回 True，用来决定 Uvicorn 是否开启热重载。
