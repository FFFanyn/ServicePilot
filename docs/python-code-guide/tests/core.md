# tests/core：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

通用模型构造和配置校验的测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [test_llm.py](../../../tests/core/test_llm.py) | 针对 通用模型工厂 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 6 |
| [test_settings.py](../../../tests/core/test_settings.py) | 针对 环境配置与验证 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 20 |

## 阅读时先掌握的关系

模型工厂测试通常只构造客户端并检查参数，不验证网络请求成功。Settings 测试通过禁用 .env 或替换环境减少本机影响。test_settings_azure_deployment_names 当前只有 pass，不提供有效覆盖。

## test_llm.py

源码：[tests/core/test_llm.py](../../../tests/core/test_llm.py)

针对 通用模型工厂 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_get_model_openai（函数/方法）

位置：[test_llm.py 第 19 行](../../../tests/core/test_llm.py#L19)。

```python
def test_get_model_openai():
```

检查 OpenAI 枚举生成 ChatOpenAI，模型名与流式配置正确。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_model_anthropic（函数/方法）

位置：[test_llm.py 第 27 行](../../../tests/core/test_llm.py#L27)。

```python
def test_get_model_anthropic():
```

检查 Anthropic 枚举生成 ChatAnthropic，模型、温度和流式开关正确。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_model_groq（函数/方法）

位置：[test_llm.py 第 36 行](../../../tests/core/test_llm.py#L36)。

```python
def test_get_model_groq():
```

检查 Groq 普通模型构造类型、模型名与温度。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_model_groq_guard（函数/方法）

位置：[test_llm.py 第 44 行](../../../tests/core/test_llm.py#L44)。

```python
def test_get_model_groq_guard():
```

检查安全模型使用预期标识并设置接近零的温度。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_model_ollama（函数/方法）

位置：[test_llm.py 第 52 行](../../../tests/core/test_llm.py#L52)。

```python
def test_get_model_ollama():
```

替换本地模型配置，检查 Ollama 实例的模型名与温度。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_get_model_invalid（函数/方法）

位置：[test_llm.py 第 60 行](../../../tests/core/test_llm.py#L60)。

```python
def test_get_model_invalid():
```

不支持的模型标识必须抛 ValueError。

**关键调用导航**：`get_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_settings.py

源码：[tests/core/test_settings.py](../../../tests/core/test_settings.py)

针对 环境配置与验证 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_check_str_is_http（函数/方法）

位置：[test_settings.py 第 18 行](../../../tests/core/test_settings.py#L18)。

```python
def test_check_str_is_http():
```

验证 HTTP/HTTPS 地址通过并保持规范形式，非法文本和 FTP 地址被拒绝。

**关键调用导航**：`check_str_is_http`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_settings_default_values（函数/方法）

位置：[test_settings.py 第 30 行](../../../tests/core/test_settings.py#L30)。

```python
def test_settings_default_values():
```

在不读 .env 的条件下检查默认监听主机、端口和 AWS 开关。

### test_settings_no_api_keys（函数/方法）

位置：[test_settings.py 第 37 行](../../../tests/core/test_settings.py#L37)。

```python
def test_settings_no_api_keys():
```

清空环境并禁用 .env，构造设置必须因没有模型提供方而失败。

### test_settings_with_openai_key（函数/方法）

位置：[test_settings.py 第 44 行](../../../tests/core/test_settings.py#L44)。

```python
def test_settings_with_openai_key():
```

仅配置 OpenAI 时，密钥应包装为 SecretStr、默认模型及模型全集正确。

### test_settings_with_anthropic_key（函数/方法）

位置：[test_settings.py 第 52 行](../../../tests/core/test_settings.py#L52)。

```python
def test_settings_with_anthropic_key():
```

仅配置 Anthropic 时检查默认模型、凭据和可用枚举集合。

### test_settings_with_vertexai_credentials_file（函数/方法）

位置：[test_settings.py 第 60 行](../../../tests/core/test_settings.py#L60)。

```python
def test_settings_with_vertexai_credentials_file():
```

配置 Vertex AI 凭据路径时检查密钥包装、默认模型与可用集合。

### test_settings_with_multiple_api_keys（函数/方法）

位置：[test_settings.py 第 68 行](../../../tests/core/test_settings.py#L68)。

```python
def test_settings_with_multiple_api_keys():
```

同时启用 OpenAI 与 Anthropic，检查可用模型取并集，默认值按既定顺序优先 OpenAI。

### test_settings_base_url（函数/方法）

位置：[test_settings.py 第 88 行](../../../tests/core/test_settings.py#L88)。

```python
def test_settings_base_url():
```

覆盖 HOST/PORT，检查计算字段 BASE_URL 正确拼接。

### test_settings_is_dev（函数/方法）

位置：[test_settings.py 第 93 行](../../../tests/core/test_settings.py#L93)。

```python
def test_settings_is_dev():
```

分别用 dev 与 prod 模式检查开发环境判断。

**关键调用导航**：`settings.is_dev`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_settings_with_azure_openai_key（函数/方法）

位置：[test_settings.py 第 101 行](../../../tests/core/test_settings.py#L101)。

```python
def test_settings_with_azure_openai_key():
```

配置 Azure 密钥、端点和完整部署映射，检查默认模型及可用集合。

### test_settings_with_both_openai_and_azure（函数/方法）

位置：[test_settings.py 第 117 行](../../../tests/core/test_settings.py#L117)。

```python
def test_settings_with_both_openai_and_azure():
```

同时启用 OpenAI/Azure，检查可用模型并集和默认优先级。

### test_settings_azure_deployment_names（函数/方法）

位置：[test_settings.py 第 139 行](../../../tests/core/test_settings.py#L139)。

```python
def test_settings_azure_deployment_names():
```

当前函数只有 pass，属于占位项，没有实际验证任何行为，不能计为部署映射覆盖。

### test_settings_azure_missing_deployment_names（函数/方法）

位置：[test_settings.py 第 144 行](../../../tests/core/test_settings.py#L144)。

```python
def test_settings_azure_missing_deployment_names():
```

Azure 提供方缺部署映射时要求配置验证失败。

### test_settings_azure_deployment_map（函数/方法）

位置：[test_settings.py 第 157 行](../../../tests/core/test_settings.py#L157)。

```python
def test_settings_azure_deployment_map():
```

检查环境中的 JSON 部署映射解析为预期字典。

### test_settings_azure_invalid_deployment_map（函数/方法）

位置：[test_settings.py 第 174 行](../../../tests/core/test_settings.py#L174)。

```python
def test_settings_azure_invalid_deployment_map():
```

缺少必需 gpt-4o-mini 映射时要求报错，避免部分配置被接受。

### test_settings_azure_openai（函数/方法）

位置：[test_settings.py 第 188 行](../../../tests/core/test_settings.py#L188)。

```python
def test_settings_azure_openai():
```

检查 Azure 密钥、端点和 JSON 部署映射的组合读取。

### test_log_level_enum（函数/方法）

位置：[test_settings.py 第 205 行](../../../tests/core/test_settings.py#L205)。

```python
def test_log_level_enum():
```

逐项比较日志枚举转换结果与 logging 整数常量。

**关键调用导航**：`LogLevel.DEBUG.to_logging_level`、`LogLevel.INFO.to_logging_level`、`LogLevel.WARNING.to_logging_level`、`LogLevel.ERROR.to_logging_level`、`LogLevel.CRITICAL.to_logging_level`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_settings_log_level_default（函数/方法）

位置：[test_settings.py 第 214 行](../../../tests/core/test_settings.py#L214)。

```python
def test_settings_log_level_default():
```

检查默认 WARNING 及其整数映射。

**关键调用导航**：`settings.LOG_LEVEL.to_logging_level`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_settings_log_level_from_env（函数/方法）

位置：[test_settings.py 第 222 行](../../../tests/core/test_settings.py#L222)。

```python
def test_settings_log_level_from_env():
```

设置 DEBUG 环境变量后检查枚举转换与整数级别。

**关键调用导航**：`settings.LOG_LEVEL.to_logging_level`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_settings_log_level_invalid（函数/方法）

位置：[test_settings.py 第 230 行](../../../tests/core/test_settings.py#L230)。

```python
def test_settings_log_level_invalid():
```

非法日志字符串必须触发设置验证错误。
