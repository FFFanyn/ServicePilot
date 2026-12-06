# tests：Python 源码详解

[返回总索引](README.md)

## 本目录负责什么

pytest 全局配置和公共环境隔离夹具。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [conftest.py](../../tests/conftest.py) | 本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。 | 4 |

## 阅读时先掌握的关系

conftest.py 的钩子会在测试收集阶段生效。默认跳过 docker 标记，显式 --run-docker 才启用依赖容器的用例。本文对源码进行静态解释，没有把“存在测试”写成“测试通过”。

## conftest.py

源码：[tests/conftest.py](../../tests/conftest.py)

本目录 pytest 公共夹具，为测试准备模拟对象与隔离环境；pytest 会自动发现，无需测试逐项显式导入。

### pytest_addoption（函数/方法）

位置：[conftest.py 第 7 行](../../tests/conftest.py#L7)。

```python
def pytest_addoption(parser):
```

向 pytest 增加 --run-docker 开关，默认 False，控制是否允许执行依赖容器的测试。

**参数理解**：

- `parser`：pytest 命令行选项解析器。

### pytest_configure（函数/方法）

位置：[conftest.py 第 13 行](../../tests/conftest.py#L13)。

```python
def pytest_configure(config):
```

注册 docker 标记的含义，避免未知标记告警。

**参数理解**：

- `config`：pytest 配置对象。

### pytest_collection_modifyitems（函数/方法）

位置：[conftest.py 第 17 行](../../tests/conftest.py#L17)。

```python
def pytest_collection_modifyitems(config, items):
```

收集测试后检查开关；未显式启用时给所有 docker 标记用例加 skip，使普通测试不依赖运行中的容器。

**参数理解**：

- `config`：pytest 配置对象。
- `items`：已收集的测试项列表。

### mock_env（函数/方法）

位置：[conftest.py 第 26 行](../../tests/conftest.py#L26)。

```python
def mock_env():
```

环境隔离夹具：清空应用环境变量，仅保留 Windows 主目录和系统路径相关变量，yield 后恢复原环境，防止本机配置干扰测试。
