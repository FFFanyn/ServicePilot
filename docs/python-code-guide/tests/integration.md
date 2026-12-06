# tests/integration：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

需要运行中 Docker 服务及真实模型环境的集成测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [test_service_e2e.py](../../../tests/integration/test_service_e2e.py) | 针对 运行中容器服务与页面 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 2 |

## 阅读时先掌握的关系

本目录用例标记为 docker，默认跳过；需要已启动的容器服务及可用模型配置。真实模型输出存在非确定性，当前断言主要保证协议成功和消息非空，不代表完整回答质量。

## test_service_e2e.py

源码：[tests/integration/test_service_e2e.py](../../../tests/integration/test_service_e2e.py)

针对 运行中容器服务与页面 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_service_with_deepseek（函数/方法）

位置：[test_service_e2e.py 第 12 行](../../../tests/integration/test_service_e2e.py#L12)。

```python
def test_service_with_deepseek():
```

通过真实 AgentClient 请求运行中的客服服务，检查返回非空 AI 消息；依赖容器、服务及可用模型密钥。

**关键调用导航**：`client.invoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_service_with_app（函数/方法）

位置：[test_service_e2e.py 第 21 行](../../../tests/integration/test_service_e2e.py#L21)。

```python
def test_service_with_app():
```

用 AppTest 连接运行中后端，检查中文欢迎语、用户输入和非空助手回复，且界面没有异常；属于整链路环境测试。
