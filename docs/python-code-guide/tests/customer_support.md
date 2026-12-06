# tests/customer_support：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

客服业务、RAG、工具图、运行模式和待确认动作的测试。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [test_confirmation.py](../../../tests/customer_support/test_confirmation.py) | 针对 待确认动作写入与重复中断 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_deepseek_agent.py](../../../tests/customer_support/test_deepseek_agent.py) | 针对 客服工具图与规则路由 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 9 |
| [test_deepseek_runtime.py](../../../tests/customer_support/test_deepseek_runtime.py) | 针对 DeepSeek 专用运行配置 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 4 |
| [test_mysql_store.py](../../../tests/customer_support/test_mysql_store.py) | 针对 工单时间显示转换 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 3 |
| [test_olist_store.py](../../../tests/customer_support/test_olist_store.py) | 针对 Olist 查询与退款/工单 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 5 |
| [test_rag.py](../../../tests/customer_support/test_rag.py) | 针对 政策解析、索引与检索 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 7 |
| [test_store.py](../../../tests/customer_support/test_store.py) | 针对 统一业务后端与演示规则 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。 | 4 |

## 阅读时先掌握的关系

理解顺序建议为 test_store → test_olist_store → test_rag → test_deepseek_agent → test_deepseek_runtime → test_confirmation。多数用临时库、假模型和 Mock 隔离外部服务。

HashEmbeddings 只能验证向量接口与检索逻辑，不能用其结果代表 BGE 模型质量；MySQL 时间转换测试也未连接真实 MySQL。test_confirmation 只验证部分动作创建场景，不能据此认定状态决策、过期处理或主流程集成已完整覆盖。

## test_confirmation.py

源码：[tests/customer_support/test_confirmation.py](../../../tests/customer_support/test_confirmation.py)

针对 待确认动作写入与重复中断 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_create_pending_action（函数/方法）

位置：[test_confirmation.py 第 12 行](../../../tests/customer_support/test_confirmation.py#L12)。

```python
def test_create_pending_action(monkeypatch):
```

用模拟连接捕获 INSERT 和参数，检查初始 pending 状态、会话/中断关联、参数 JSON、默认十五分钟到期时间及返回值一致性；不实际连接 MySQL。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`confirmation.create_pending_action`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_duplicate_interrupt_returns_existing_action（函数/方法）

位置：[test_confirmation.py 第 48 行](../../../tests/customer_support/test_confirmation.py#L48)。

```python
def test_duplicate_interrupt_returns_existing_action(monkeypatch):
```

模拟 MySQL 唯一键 1062 冲突，令回查返回相同用户/工具/参数，验证函数复用原动作且执行回滚与查询。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`confirmation.create_pending_action`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_duplicate_interrupt_with_different_arguments_raises（函数/方法）

位置：[test_confirmation.py 第 87 行](../../../tests/customer_support/test_confirmation.py#L87)。

```python
def test_duplicate_interrupt_with_different_arguments_raises(monkeypatch):
```

模拟同一中断的重复插入但参数不一致，验证抛出 ValueError，避免把另一组写操作错误地当成同一确认请求。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`confirmation.create_pending_action`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_deepseek_agent.py

源码：[tests/customer_support/test_deepseek_agent.py](../../../tests/customer_support/test_deepseek_agent.py)

针对 客服工具图与规则路由 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### FakeToolModel（类）

位置：[test_deepseek_agent.py 第 20 行](../../../tests/customer_support/test_deepseek_agent.py#L20)。

```python
class FakeToolModel(FakeMessagesListChatModel):
```

可按预设消息返回的假模型，支持工具绑定接口，用于确定性运行真实工具图。

**本类方法**：`bind_tools`，逐项见后文。

### FakeToolModel.bind_tools（函数/方法）

位置：[test_deepseek_agent.py 第 21 行](../../../tests/customer_support/test_deepseek_agent.py#L21)。

```python
def bind_tools(self, tools, **kwargs):
```

直接返回自身，忽略工具绑定配置，保证预置响应不会被外部模型客户端替换。

### isolated_business_db（函数/方法）

位置：[test_deepseek_agent.py 第 26 行](../../../tests/customer_support/test_deepseek_agent.py#L26)。

```python
def isolated_business_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
```

把演示数据库默认路径切换到 tmp_path 下的临时文件，避免工具图测试写入项目业务库。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。
- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

### test_qwen_graph_executes_read_only_order_tool（函数/方法）

位置：[test_deepseek_agent.py 第 31 行](../../../tests/customer_support/test_deepseek_agent.py#L31)。

```python
async def test_qwen_graph_executes_read_only_order_tool(isolated_business_db):
```

虽然函数名残留 qwen，实际向当前 build_customer_support_graph 注入假模型，验证订单只读工具执行、ToolMessage 包含运输状态，最终响应符合预设。

**参数理解**：

- `isolated_business_db`：把演示数据库默认路径切换到 tmp_path 下的临时文件，避免工具图测试写入项目业务库。

**关键调用导航**：`build_customer_support_graph`、`graph.ainvoke`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_ticket_tool_is_interrupted_until_approved（函数/方法）

位置：[test_deepseek_agent.py 第 59 行](../../../tests/customer_support/test_deepseek_agent.py#L59)。

```python
async def test_ticket_tool_is_interrupted_until_approved(isolated_business_db):
```

使用内存检查点运行建单工具图，验证先产生待确认中断，再用 approve 恢复，随后出现真实工单工具结果和最终消息。

**参数理解**：

- `isolated_business_db`：把演示数据库默认路径切换到 tmp_path 下的临时文件，避免工具图测试写入项目业务库。

**关键调用导航**：`build_customer_support_graph`、`graph.ainvoke`、`_format_interrupt`、`_hitl_resume_value`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_non_confirmation_rejects_write_action（函数/方法）

位置：[test_deepseek_agent.py 第 105 行](../../../tests/customer_support/test_deepseek_agent.py#L105)。

```python
def test_non_confirmation_rejects_write_action():
```

验证非明确确认文本被转换为 reject 决策，写操作不会因含糊回复获批。

**关键调用导航**：`_hitl_resume_value`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_clear_business_intents_get_deterministic_tool_routing（函数/方法）

位置：[test_deepseek_agent.py 第 115 行](../../../tests/customer_support/test_deepseek_agent.py#L115)。

```python
def test_clear_business_intents_get_deterministic_tool_routing():
```

检查政策、订单和退款问题的规则路由，以及普通问候返回 None；测试规则选择而非真实模型推理。

**关键调用导航**：`_forced_tool_for_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_deterministic_router_covers_extended_policy_intents（函数/方法）

位置：[test_deepseek_agent.py 第 128 行](../../../tests/customer_support/test_deepseek_agent.py#L128)。

```python
def test_deterministic_router_covers_extended_policy_intents():
```

检查优惠券、支付、地址和验证码等政策表达都能进入 search_policy。

**关键调用导航**：`_forced_tool_for_message`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_middleware_reads_latest_message_from_agent_state（函数/方法）

位置：[test_deepseek_agent.py 第 136 行](../../../tests/customer_support/test_deepseek_agent.py#L136)。

```python
async def test_middleware_reads_latest_message_from_agent_state():
```

构造 request.messages 与状态历史不同的请求，捕获 handler 收到的覆盖配置，验证中间件优先读取状态最新消息并设置正确工具。

### test_middleware_reads_latest_message_from_agent_state.handler（函数/方法）

位置：[test_deepseek_agent.py 第 146 行](../../../tests/customer_support/test_deepseek_agent.py#L146)。

```python
async def handler(updated_request):
```

测试内部的异步处理器替身，记录中间件提交的新请求并返回固定 ModelResponse，供外层断言检查。

## test_deepseek_runtime.py

源码：[tests/customer_support/test_deepseek_runtime.py](../../../tests/customer_support/test_deepseek_runtime.py)

针对 DeepSeek 专用运行配置 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_only_customer_support_is_registered（函数/方法）

位置：[test_deepseek_runtime.py 第 12 行](../../../tests/customer_support/test_deepseek_runtime.py#L12)。

```python
def test_only_customer_support_is_registered():
```

断言当前只注册 customer-support 且它是默认智能体，防止旧模板示例误暴露。

**关键调用导航**：`get_all_agent_info`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_missing_key_fails_instead_of_loading_fallback（函数/方法）

位置：[test_deepseek_runtime.py 第 18 行](../../../tests/customer_support/test_deepseek_runtime.py#L18)。

```python
async def test_missing_key_fails_instead_of_loading_fallback(monkeypatch):
```

清空 DeepSeek 密钥后尝试加载，要求抛配置错误且保持未加载/无图状态，验证不会悄悄切换到其他实现。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`agent.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_load_uses_deepseek_model（函数/方法）

位置：[test_deepseek_runtime.py 第 28 行](../../../tests/customer_support/test_deepseek_runtime.py#L28)。

```python
async def test_load_uses_deepseek_model():
```

替换图构造器并检查传入模型固定为 deepseek-flash、禁用思考，同时 get_graph 返回构造结果。

**关键调用导航**：`agent.load`、`agent.get_graph`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_connection_check_uses_same_model_configuration（函数/方法）

位置：[test_deepseek_runtime.py 第 38 行](../../../tests/customer_support/test_deepseek_runtime.py#L38)。

```python
def test_connection_check_uses_same_model_configuration():
```

直接检查共用模型工厂的模型名、流式开关和六十秒超时，保证连通测试配置与客服路径一致。

**关键调用导航**：`_build_deepseek_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_mysql_store.py

源码：[tests/customer_support/test_mysql_store.py](../../../tests/customer_support/test_mysql_store.py)

针对 工单时间显示转换 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_created_at_for_display_converts_legacy_naive_utc（函数/方法）

位置：[test_mysql_store.py 第 4 行](../../../tests/customer_support/test_mysql_store.py#L4)。

```python
def test_created_at_for_display_converts_legacy_naive_utc() -> None:
```

检查旧的无时区 UTC 工单时间加八小时显示为北京时间。

**关键调用导航**：`_created_at_for_display`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_created_at_for_display_converts_explicit_utc_offset（函数/方法）

位置：[test_mysql_store.py 第 8 行](../../../tests/customer_support/test_mysql_store.py#L8)。

```python
def test_created_at_for_display_converts_explicit_utc_offset() -> None:
```

检查显式 +00:00 偏移格式也得到正确北京时间。

**关键调用导航**：`_created_at_for_display`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_created_at_for_display_preserves_unknown_value（函数/方法）

位置：[test_mysql_store.py 第 15 行](../../../tests/customer_support/test_mysql_store.py#L15)。

```python
def test_created_at_for_display_preserves_unknown_value() -> None:
```

检查无法解析的时间字符串保持不变，防止只读浏览器因脏值直接失败。

**关键调用导航**：`_created_at_for_display`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_olist_store.py

源码：[tests/customer_support/test_olist_store.py](../../../tests/customer_support/test_olist_store.py)

针对 Olist 查询与退款/工单 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### olist_db（函数/方法）

位置：[test_olist_store.py 第 17 行](../../../tests/customer_support/test_olist_store.py#L17)。

```python
def olist_db(tmp_path: Path) -> Path:
```

在临时目录创建最小 Olist 结构及固定订单、客户、支付等样本，返回数据库路径，让查询与建单测试不依赖原始数据集。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

### test_olist_order_query_and_identity_check（函数/方法）

位置：[test_olist_store.py 第 87 行](../../../tests/customer_support/test_olist_store.py#L87)。

```python
def test_olist_order_query_and_identity_check(olist_db: Path):
```

检查正确凭据可得到状态、类别、金额和来源；错误凭据与不存在订单返回相同错误。

**参数理解**：

- `olist_db`：在临时目录创建最小 Olist 结构及固定订单、客户、支付等样本，返回数据库路径，让查询与建单测试不依赖原始数据集。

**关键调用导航**：`get_olist_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_missing_item_condition_requires_manual_refund_review（函数/方法）

位置：[test_olist_store.py 第 100 行](../../../tests/customer_support/test_olist_store.py#L100)。

```python
def test_missing_item_condition_requires_manual_refund_review(olist_db: Path):
```

对七天窗口内但没有拆封字段的订单，要求 eligible=None、人工审核标志为 True，并说明缺失原因。

**参数理解**：

- `olist_db`：在临时目录创建最小 Olist 结构及固定订单、客户、支付等样本，返回数据库路径，让查询与建单测试不依赖原始数据集。

**关键调用导航**：`olist_refund_eligibility`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_olist_ticket_is_idempotent（函数/方法）

位置：[test_olist_store.py 第 108 行](../../../tests/customer_support/test_olist_store.py#L108)。

```python
def test_olist_ticket_is_idempotent(olist_db: Path):
```

同一幂等键连续创建 Olist 工单，断言编号一致且第二次标记重复。

**参数理解**：

- `olist_db`：在临时目录创建最小 Olist 结构及固定订单、客户、支付等样本，返回数据库路径，让查询与建单测试不依赖原始数据集。

**关键调用导航**：`create_olist_support_ticket`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_unified_store_dispatches_ol_alias（函数/方法）

位置：[test_olist_store.py 第 121 行](../../../tests/customer_support/test_olist_store.py#L121)。

```python
def test_unified_store_dispatches_ol_alias( olist_db: Path, monkeypatch: pytest.MonkeyPatch, ):
```

替换默认 Olist 数据库，检查 OL 别名识别并通过统一 store 查询得到 Olist 来源，验证后端分派。

**参数理解**：

- `olist_db`：在临时目录创建最小 Olist 结构及固定订单、客户、支付等样本，返回数据库路径，让查询与建单测试不依赖原始数据集。
- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`get_order_status`、`is_olist_order_id`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_rag.py

源码：[tests/customer_support/test_rag.py](../../../tests/customer_support/test_rag.py)

针对 政策解析、索引与检索 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### HashEmbeddings（类）

位置：[test_rag.py 第 12 行](../../../tests/customer_support/test_rag.py#L12)。

```python
class HashEmbeddings(Embeddings):
```

三十二维确定性哈希向量测试替身，用来验证检索管道，不代表真实 BGE 的语义效果。

**字段或枚举定义摘录**：

```python
    dimensions = 32
```

**本类方法**：`_embed`、`embed_documents`、`embed_query`，逐项见后文。

### HashEmbeddings._embed（函数/方法）

位置：[test_rag.py 第 17 行](../../../tests/customer_support/test_rag.py#L17)。

```python
def _embed(self, text: str) -> list[float]:
```

遍历文本二元组，使用 SHA-1 把词元映射到三十二个桶并计数，返回固定长度浮点向量。

### HashEmbeddings.embed_documents（函数/方法）

位置：[test_rag.py 第 25 行](../../../tests/customer_support/test_rag.py#L25)。

```python
def embed_documents(self, texts: list[str]) -> list[list[float]]:
```

对每段输入调用 _embed 并返回向量列表，满足文档编码接口。

**关键调用导航**：`self._embed`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### HashEmbeddings.embed_query（函数/方法）

位置：[test_rag.py 第 28 行](../../../tests/customer_support/test_rag.py#L28)。

```python
def embed_query(self, text: str) -> list[float]:
```

对单个问题调用 _embed，满足查询编码接口。

**关键调用导航**：`self._embed`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_policy_markdown_is_parsed_and_chunked（函数/方法）

位置：[test_rag.py 第 32 行](../../../tests/customer_support/test_rag.py#L32)。

```python
def test_policy_markdown_is_parsed_and_chunked():
```

断言政策解析得到固定十六章、切片不少于章节数，且切片元数据含政策来源。

**关键调用导航**：`load_policy_sections`、`load_policy_chunks`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_hybrid_search_returns_cited_policy（函数/方法）

位置：[test_rag.py 第 58 行](../../../tests/customer_support/test_rag.py#L58)。

```python
def test_hybrid_search_returns_cited_policy(tmp_path: Path):
```

注入哈希向量与临时 Chroma，查询进水保修问题，检查主命中章节、正文与两路排名元数据。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`knowledge_base.search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_index_is_reused_when_policy_does_not_change（函数/方法）

位置：[test_rag.py 第 72 行](../../../tests/customer_support/test_rag.py#L72)。

```python
def test_index_is_reused_when_policy_does_not_change(tmp_path: Path):
```

连续两次确保索引，比较切片数与 manifest 文本不变，验证稳定源无需更新索引清单。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`knowledge_base.ensure_index`、`load_policy_chunks`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_dense_search_can_reject_unrelated_question（函数/方法）

位置：[test_rag.py 第 86 行](../../../tests/customer_support/test_rag.py#L86)。

```python
def test_dense_search_can_reject_unrelated_question(tmp_path: Path):
```

提高相关阈值后查询算法复杂度问题，要求 dense 检索返回空结果，检查拒答路径。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`knowledge_base.search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## test_store.py

源码：[tests/customer_support/test_store.py](../../../tests/customer_support/test_store.py)

针对 统一业务后端与演示规则 的测试集合。下文描述测试意图和断言，不表示本次已经执行并通过。

### test_mysql_backend_dispatch（函数/方法）

位置：[test_store.py 第 13 行](../../../tests/customer_support/test_store.py#L13)。

```python
def test_mysql_backend_dispatch(monkeypatch: pytest.MonkeyPatch):
```

设置 mysql 模式并替换 MySQL 查询入口，验证统一 store 把请求交给配置后端。

**参数理解**：

- `monkeypatch`：pytest 提供的临时环境变量/属性替换工具，用例结束后自动恢复。

**关键调用导航**：`get_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_seed_orders_and_identity_check（函数/方法）

位置：[test_store.py 第 33 行](../../../tests/customer_support/test_store.py#L33)。

```python
def test_seed_orders_and_identity_check(tmp_path: Path):
```

在临时演示库验证种子订单及正确身份，检查错误身份和不存在订单的统一失败结构。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`initialize_database`、`get_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_refund_policy_has_positive_and_negative_cases（函数/方法）

位置：[test_store.py 第 51 行](../../../tests/customer_support/test_store.py#L51)。

```python
def test_refund_policy_has_positive_and_negative_cases(tmp_path: Path):
```

检查七天内未拆封订单通过、超期订单拒绝、运输中订单拒绝，并验证解释原因。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`refund_eligibility`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### test_ticket_creation_is_idempotent（函数/方法）

位置：[test_store.py 第 65 行](../../../tests/customer_support/test_store.py#L65)。

```python
def test_ticket_creation_is_idempotent(tmp_path: Path):
```

对演示订单以同一幂等键重复建单，检查首次成功且非重复、第二次复用编号。

**参数理解**：

- `tmp_path`：pytest 提供的独立临时目录。

**关键调用导航**：`create_support_ticket`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
