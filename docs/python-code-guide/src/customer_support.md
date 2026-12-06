# src/customer_support：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

电商领域层：政策检索、订单身份校验、退款规则、工单幂等写入，以及独立的待确认动作存储。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/customer_support/__init__.py) | 包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。 | 0 |
| [confirmation.py](../../../src/customer_support/confirmation.py) | 独立的 MySQL 待确认动作管理模块，记录中断对应的参数、状态、用户和有效期；当前服务主流程尚未调用它。 | 5 |
| [mysql_store.py](../../../src/customer_support/mysql_store.py) | MySQL 业务实现，同时支持演示订单和 Olist 数据，并提供只读表浏览与工单显示时间转换。 | 11 |
| [olist_store.py](../../../src/customer_support/olist_store.py) | 读取导入的 Olist SQLite 快照，提供聚合订单查询、有限字段退款判断和关联工单写入。 | 5 |
| [policy.py](../../../src/rag/policy.py) | 政策 Markdown 的章节数据结构与解析入口，以及返回最佳政策和引用的业务检索接口。 | 2 |
| [rag.py](../../../src/rag/retrieval.py) | 电商政策的本地中文检索管道：章节切片、BGE 编码、Chroma 持久化、词法检索、排名融合及低相关拒答。 | 17 |
| [store.py](../../../src/customer_support/store.py) | 业务统一分派层，同时实现三笔演示订单的 SQLite 查询、退款规则和幂等建单。 | 6 |
| [tools.py](../../../src/customer_support/tools.py) | 把领域函数包装成四个 LangChain 工具，定义模型可见参数，并在建单前再次验证身份及生成幂等键。 | 4 |

## 阅读时先掌握的关系

推荐调用顺序：tools.py（模型边界）→ store.py（后端分派）→ mysql_store.py 或 olist_store.py（数据操作）。政策问题走 policy.search_policy → rag.PolicyKnowledgeBase.search。

业务后端由 BUSINESS_DATABASE_TYPE 控制；对话检查点由 DATABASE_TYPE 控制。显式 db_path 能让演示订单绕过 MySQL，但统一分派中的 OL 订单调用并未把该路径透传给 Olist 函数；测试 Olist 时应直接传其 db_path 或替换 DEFAULT_OLIST_DB_PATH。

退款资格是演示业务规则计算，不是实际退款交易。Olist 的时间字段以导入快照计算，且没有商品拆封状态，窗口内返回“需要人工审核”是未知结论，不应当成退款批准。

幂等键配合数据库唯一约束限制重复工单。MySQL 建单显式处理唯一键并发竞争；两种 SQLite 路径只先查后写，没有相同的冲突回查兜底。底层建单函数不负责手机号校验与人工批准，不能绕过 tools/图后仍假定这些保护存在。

confirmation.py 直接依赖 MySQL pending_actions 表。当前 service._handle_input 仍只根据 LangGraph 中断恢复，未调用 create_pending_action/decide_pending_action；_extract_ticket_interrupt 也尚未接入主流程。因此不能把独立动作表的状态变化等同于图已获批准或工具已执行。

复杂度：章节解析与切片随原文字数线性增长；词法检索扫描全部切片并全量排序，固定切片长度下约为 O(N log N)。混合检索仍包含此全量词法路径，不能整体宣称为向量近邻查询复杂度。每次非空 search 都先 ensure_index，会重新读文档、切片和校验指纹；没有改动时省掉的是重建向量，而非所有校验工作。

## __init__.py

源码：[src/customer_support/__init__.py](../../../src/customer_support/__init__.py)

包初始化与公开接口整理。通过导入与 __all__ 暴露本包的公共对象；导入本包可能连带执行被导入模块的顶层代码。

**公开导出**：

```python
__all__ = [
    "create_support_ticket",
    "get_order_status",
    "initialize_database",
    "refund_eligibility",
]
```

**函数情况**：此文件没有自行定义函数或类。应关注顶层导入、初始化语句和直接运行分支，不能因为没有 `def` 就忽略它的作用。

## confirmation.py

源码：[src/customer_support/confirmation.py](../../../src/customer_support/confirmation.py)

独立的 MySQL 待确认动作管理模块，记录中断对应的参数、状态、用户和有效期；当前服务主流程尚未调用它。

### create_pending_action（函数/方法）

位置：[confirmation.py 第 14 行](../../../src/customer_support/confirmation.py#L14)。

```python
def create_pending_action( *, thread_id: str, user_id: str, interrupt_id: str, tool_name: str, arguments: dict[str, Any], ttl_seconds: int = 900, ) -> dict[str, Any]:
```

校验会话、用户、中断、工具标识及有效期，生成 UUID，将参数 JSON、pending 状态和 UTC 无时区时间写入 pending_actions。遇到 MySQL 1062 重复键时回查同会话同中断记录：用户、工具、参数相同则复用，否则报错；其他失败回滚。默认有效期十五分钟。

**参数理解**：

- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `interrupt_id`：LangGraph 中断标识，用于重复动作识别。
- `tool_name`：待执行工具的注册名称。
- `arguments`：待确认工具的参数字典。
- `ttl_seconds`：待确认动作有效时长，单位为秒。

**关键调用导航**：`_connect`、`get_action_by_interrupt_id`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_action_by_interrupt_id（函数/方法）

位置：[confirmation.py 第 129 行](../../../src/customer_support/confirmation.py#L129)。

```python
def get_action_by_interrupt_id( *, thread_id: str, interrupt_id: str ) -> dict[str, Any] | None:
```

按 thread_id 与 interrupt_id 查询已有动作，JSON 反序列化参数并将到期时间转 ISO 文本；无记录返回 None。这个入口用于处理中断重复投递。

**参数理解**：

- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `interrupt_id`：LangGraph 中断标识，用于重复动作识别。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_pending_action（函数/方法）

位置：[confirmation.py 第 171 行](../../../src/customer_support/confirmation.py#L171)。

```python
def get_pending_action(action_id: str) -> dict[str, Any] | None:
```

按动作 ID 查询完整动作记录，包括参数、结果和创建/更新时间；把 JSON 字段还原为对象，无记录返回 None。该函数自身不校验调用人的用户身份，也不筛选状态。

**参数理解**：

- `action_id`：待确认动作的独立标识。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### decide_pending_action（函数/方法）

位置：[confirmation.py 第 220 行](../../../src/customer_support/confirmation.py#L220)。

```python
def decide_pending_action( *, action_id: str, thread_id: str, user_id: str, decision: str, ) -> bool:
```

把 approve/reject 映射为 approved/rejected，执行带动作、会话、用户、pending 状态和未过期条件的 UPDATE。只有恰好更新一行才返回 True；不符合条件返回 False，非法决策或空标识抛 ValueError。只更改状态，不执行工具。

**参数理解**：

- `action_id`：待确认动作的独立标识。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。
- `decision`：approve 或 reject，表示批准或拒绝。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### list_pending_actions（函数/方法）

位置：[confirmation.py 第 282 行](../../../src/customer_support/confirmation.py#L282)。

```python
def list_pending_actions( *, thread_id: str, user_id: str, ) -> list[dict[str, Any]]:
```

按会话和用户列出 status=pending 的动作，按创建时间排序并转换时间格式；SQL 没有过滤 expires_at，因此结果可能包含已到期但尚未改状态的记录。

**参数理解**：

- `thread_id`：会话标识，用于读取与恢复同一图检查点。
- `user_id`：用户标识，用于区分跨会话的记忆或动作归属。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## mysql_store.py

源码：[src/customer_support/mysql_store.py](../../../src/customer_support/mysql_store.py)

MySQL 业务实现，同时支持演示订单和 Olist 数据，并提供只读表浏览与工单显示时间转换。

### _created_at_for_display（函数/方法）

位置：[mysql_store.py 第 19 行](../../../src/customer_support/mysql_store.py#L19)。

```python
def _created_at_for_display(value: Any) -> Any:
```

将 datetime 或可解析时间字符串转成北京时间字符串；旧的无时区值按 UTC 解释，Z 后缀转为 UTC 偏移，未知字符串原样返回，None 保持不变。

**参数理解**：

- `value`：待检查、解析或格式化的值。

### _connect（函数/方法）

位置：[mysql_store.py 第 44 行](../../../src/customer_support/mysql_store.py#L44)。

```python
def _connect() -> pymysql.Connection:
```

从 MYSQL_* 环境变量构造短连接，使用 utf8mb4、字典游标和显式提交模式；连接超时为十秒。

### _is_olist_order（函数/方法）

位置：[mysql_store.py 第 59 行](../../../src/customer_support/mysql_store.py#L59)。

```python
def _is_olist_order(order_id: str) -> bool:
```

委托 Olist 的严格别名识别函数，保证不同后端使用同一订单分类规则。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。

**关键调用导航**：`is_olist_order_id`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _get_demo_order（函数/方法）

位置：[mysql_store.py 第 65 行](../../../src/customer_support/mysql_store.py#L65)。

```python
def _get_demo_order(order_id: str, phone_last4: str) -> dict[str, Any]:
```

按订单号和手机号后四位联查演示客户及订单，返回统一订单结构，并标明 MySQL 数据来源；查询失败采用统一验证失败响应。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _get_olist_order（函数/方法）

位置：[mysql_store.py 第 94 行](../../../src/customer_support/mysql_store.py#L94)。

```python
def _get_olist_order(order_id: str, phone_last4: str) -> dict[str, Any]:
```

执行 MySQL 版本的订单及聚合信息查询，以 LPAD 保留四位校验凭据的前导零；把 Decimal 金额与评分转换为浮点数，结果可直接 JSON 序列化。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_order_status（函数/方法）

位置：[mysql_store.py 第 191 行](../../../src/customer_support/mysql_store.py#L191)。

```python
def get_order_status(order_id: str, phone_last4: str) -> dict[str, Any]:
```

识别 OL 别名后分派真实数据查询或演示订单查询；对上层保持一致的入口。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`_is_olist_order`、`_get_olist_order`、`_get_demo_order`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### database_healthcheck（函数/方法）

位置：[mysql_store.py 第 198 行](../../../src/customer_support/mysql_store.py#L198)。

```python
def database_healthcheck() -> dict[str, Any]:
```

执行 olist_orders 行数查询，同时验证数据库可连接及迁移表可查询；返回 ready 状态和订单数，不只做网络端口探测。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### list_database_tables（函数/方法）

位置：[mysql_store.py 第 210 行](../../../src/customer_support/mysql_store.py#L210)。

```python
def list_database_tables() -> list[str]:
```

查询 information_schema 中配置数据库的表名，按名称排序；供只读浏览器显示可访问表清单。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### browse_database_table（函数/方法）

位置：[mysql_store.py 第 225 行](../../../src/customer_support/mysql_store.py#L225)。

```python
def browse_database_table( table: str, limit: int = 20, offset: int = 0, order_alias: str | None = None, ) -> dict[str, Any]:
```

先校验表名字符并确认存在，限制每页 1～100 行、非负偏移；读取总数和分页记录。仅 olist_orders 支持别名过滤，工单 created_at 转北京时间。total 仍是全表行数，不是过滤后的计数。

**参数理解**：

- `table`：待查询或迁移的表名。
- `limit`：最大记录数、候选数或可选导入订单数，按所在函数区分。
- `offset`：分页起始偏移。
- `order_alias`：可选 OL 订单别名过滤条件。

**关键调用导航**：`list_database_tables`、`_connect`、`_created_at_for_display`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### refund_eligibility（函数/方法）

位置：[mysql_store.py 第 261 行](../../../src/customer_support/mysql_store.py#L261)。

```python
def refund_eligibility(order_id: str, phone_last4: str) -> dict[str, Any]:
```

统一查询身份与订单状态，再判断七天窗口；Olist 窗口内因缺字段转人工，演示订单继续判断未拆封。只返回资格结论，不发起支付退款。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`get_order_status`、`_is_olist_order`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### create_support_ticket（函数/方法）

位置：[mysql_store.py 第 311 行](../../../src/customer_support/mysql_store.py#L311)。

```python
def create_support_ticket( order_id: str, category: str, summary: str, idempotency_key: str, ) -> dict[str, Any]:
```

按订单类型选择工单表和编号前缀，先回查幂等键再验证订单并插入。成功后提交；若并发请求触发唯一键错误则回滚并按幂等键查询已有工单，找到后返回 duplicate=True，否则继续抛错。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `category`：工单问题分类。
- `summary`：工单摘要。
- `idempotency_key`：重复请求识别键，数据库唯一约束据此复用工单。

**关键调用导航**：`_is_olist_order`、`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## olist_store.py

源码：[src/customer_support/olist_store.py](../../../src/customer_support/olist_store.py)

读取导入的 Olist SQLite 快照，提供聚合订单查询、有限字段退款判断和关联工单写入。

### is_olist_order_id（函数/方法）

位置：[olist_store.py 第 17 行](../../../src/customer_support/olist_store.py#L17)。

```python
def is_olist_order_id(order_id: str) -> bool:
```

去首尾空格后检查是否完整匹配 OL 加六位数字，忽略大小写；不会接受额外字符或任意长度订单号。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。

### _connect（函数/方法）

位置：[olist_store.py 第 21 行](../../../src/customer_support/olist_store.py#L21)。

```python
def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
```

连接已导入的 Olist SQLite 文件，启用外键并设置按字段名读取记录；文件缺失则抛出带导入提示的 FileNotFoundError，不自动生成空库。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

### get_olist_order_status（函数/方法）

位置：[olist_store.py 第 31 行](../../../src/customer_support/olist_store.py#L31)。

```python
def get_olist_order_status( order_id: str, phone_last4: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

标准化订单别名，用演示手机号后四位校验身份；用三个聚合公共表表达式分别汇总商品、付款、评价，再与订单连接，避免一对多表直接连接造成金额重复累计。返回物流日期、延迟标记、金额、类别和来源，商品拆封状态明确标为未知。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### olist_refund_eligibility（函数/方法）

位置：[olist_store.py 第 137 行](../../../src/customer_support/olist_store.py#L137)。

```python
def olist_refund_eligibility( order_id: str, phone_last4: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

校验订单后，按数据集快照中的签收天数判断七天窗口；未签收或超期返回不符合，窗口内由于缺少拆封状态，返回 eligible=None 和 requires_manual_review=True。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`get_olist_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### create_olist_support_ticket（函数/方法）

位置：[olist_store.py 第 175 行](../../../src/customer_support/olist_store.py#L175)。

```python
def create_olist_support_ticket( order_id: str, category: str, summary: str, idempotency_key: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

连接 Olist 库，按幂等键复用工单或检查订单后生成 OTK 编号并提交；缺少数据库时返回业务错误，连接在 finally 中关闭。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `category`：工单问题分类。
- `summary`：工单摘要。
- `idempotency_key`：重复请求识别键，数据库唯一约束据此复用工单。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## policy.py

源码：[src/rag/policy.py](../../../src/rag/policy.py)

政策 Markdown 的章节数据结构与解析入口，以及返回最佳政策和引用的业务检索接口。

### PolicySection（类）

位置：[policy.py 第 13 行](../../../src/rag/policy.py#L13)。

```python
class PolicySection:
```

不可变数据类，保存单个政策章节的 title、content、source。

**字段或枚举定义摘录**：

```python
    title: str
    content: str
    source: str
```

### load_policy_sections（函数/方法）

位置：[policy.py 第 21 行](../../../src/rag/policy.py#L21)。

```python
def load_policy_sections(path: Path = POLICY_PATH) -> list[PolicySection]:
```

读取 UTF-8 Markdown，只把以“## ”开头的行当作新章节；收集章节正文并在文件末尾补上最后一节。首个二级标题之前的内容不进入结果。

**参数理解**：

- `path`：输入文件路径或接口路径，具体语义见函数职责。

### search_policy（函数/方法）

位置：[policy.py 第 52 行](../../../src/rag/policy.py#L52)。

```python
def search_policy(query: str) -> dict[str, Any]:
```

延迟导入知识库，以 hybrid 模式取前两条结果；将第一条作为主回答依据，全部命中放入 references。没有相关结果时返回带来源的固定转人工说明，不编造政策。

**参数理解**：

- `query`：待检索的问题文本。

**关键调用导航**：`get_policy_knowledge_base`、`search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## rag.py

源码：[src/rag/retrieval.py](../../../src/rag/retrieval.py)

电商政策的本地中文检索管道：章节切片、BGE 编码、Chroma 持久化、词法检索、排名融合及低相关拒答。

### FastEmbedChineseEmbeddings（类）

位置：[rag.py 第 23 行](../../../src/rag/retrieval.py#L23)。

```python
class FastEmbedChineseEmbeddings(Embeddings):
```

实现 LangChain Embeddings 接口，以 ONNX/FastEmbed 生成中文向量；模型直到首次需要向量时才加载。

**本类方法**：`__init__`、`_load_model`、`embed_documents`、`embed_query`，逐项见后文。

### FastEmbedChineseEmbeddings.__init__（函数/方法）

位置：[rag.py 第 26 行](../../../src/rag/retrieval.py#L26)。

```python
def __init__( self, model_name: str = DEFAULT_MODEL, cache_dir: Path = Path("data/models"), threads: int = 2, ) -> None:
```

保存模型名、缓存目录和推理线程数，将模型引用设为空；构造对象本身不会开始向量推理。

**参数理解**：

- `model_name`：模型枚举或向量模型名称。
- `cache_dir`：本地向量模型缓存目录。
- `threads`：本地向量推理线程数。

### FastEmbedChineseEmbeddings._load_model（函数/方法）

位置：[rag.py 第 37 行](../../../src/rag/retrieval.py#L37)。

```python
def _load_model(self) -> Any:
```

首次调用时创建缓存目录并构造 TextEmbedding，之后复用同一实例，避免每个查询重复初始化模型。

### FastEmbedChineseEmbeddings.embed_documents（函数/方法）

位置：[rag.py 第 50 行](../../../src/rag/retrieval.py#L50)。

```python
def embed_documents(self, texts: list[str]) -> list[list[float]]:
```

将知识切片作为 passage 批量编码，批大小为 32；把向量转换为普通浮点列表，供 Chroma 写入。

**参数理解**：

- `texts`：待批量编码的文本列表。

**关键调用导航**：`self._load_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### FastEmbedChineseEmbeddings.embed_query（函数/方法）

位置：[rag.py 第 55 行](../../../src/rag/retrieval.py#L55)。

```python
def embed_query(self, text: str) -> list[float]:
```

用 query 模式编码一个问题，取唯一的结果向量并转换为浮点列表；查询与文档分别采用模型对应的编码入口。

**参数理解**：

- `text`：待编码、转录清理或合成的文本。

**关键调用导航**：`self._load_model`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### split_section（函数/方法）

位置：[rag.py 第 61 行](../../../src/rag/retrieval.py#L61)。

```python
def split_section( section: PolicySection, chunk_size: int = 220, overlap: int = 40, ) -> list[Document]:
```

把一个政策章节切成默认 220 字、重叠 40 字的窗口；优先在窗口后半段的句末截断。每块写入标题、来源、序号和由内容计算的 16 位 SHA-1 标识，便于检索引用和稳定索引。chunk_size 不大于 overlap 时抛出 ValueError。

**参数理解**：

- `section`：已解析的单个政策章节。
- `chunk_size`：文本切片的目标字符长度。
- `overlap`：相邻切片保留的重叠字符数。

### load_policy_chunks（函数/方法）

位置：[rag.py 第 106 行](../../../src/rag/retrieval.py#L106)。

```python
def load_policy_chunks(path: Path = POLICY_PATH) -> list[Document]:
```

先按二级标题解析政策，再对各章节调用 split_section，展平成 Document 列表；保留章节来源而不是把整份文档混为一块。

**参数理解**：

- `path`：输入文件路径或接口路径，具体语义见函数职责。

**关键调用导航**：`load_policy_sections`、`split_section`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _search_units（函数/方法）

位置：[rag.py 第 113 行](../../../src/rag/retrieval.py#L113)。

```python
def _search_units(text: str) -> set[str]:
```

去空白并转小写，提取中文字符二元组与英文数字词元，返回去重集合。它是词法召回单元生成器，并非中文分词模型。

**参数理解**：

- `text`：待编码、转录清理或合成的文本。

### _lexical_score（函数/方法）

位置：[rag.py 第 122 行](../../../src/rag/retrieval.py#L122)。

```python
def _lexical_score(query: str, document: Document) -> float:
```

用查询词元与“章节标题＋正文”词元的交集大小除以查询词元数量；结果表示查询覆盖率，不是概率，也不是 TF-IDF。没有查询词元时返回 0。

**参数理解**：

- `query`：待检索的问题文本。
- `document`：单个待评分政策切片。

**关键调用导航**：`_search_units`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### PolicyKnowledgeBase（类）

位置：[rag.py 第 131 行](../../../src/rag/retrieval.py#L131)。

```python
class PolicyKnowledgeBase:
```

管理政策切片、持久化 Chroma、索引指纹和向量/词法融合检索；允许注入 Embeddings 以进行无网络测试。

**本类方法**：`__init__`、`manifest_path`、`_source_fingerprint`、`_new_store`、`ensure_index`、`_dense_ranking`、`_lexical_ranking`、`search`，逐项见后文。

### PolicyKnowledgeBase.__init__（函数/方法）

位置：[rag.py 第 134 行](../../../src/rag/retrieval.py#L134)。

```python
def __init__( self, policy_path: Path = POLICY_PATH, persist_directory: Path = DEFAULT_CHROMA_PATH, embedding: Embeddings | None = None, relevance_threshold: float = 0.50, ) -> None:
```

保存政策路径、索引目录、可注入的向量模型和默认 0.50 的相关性阈值；索引客户端与切片缓存初始为空。

**参数理解**：

- `policy_path`：政策 Markdown 文件路径。
- `persist_directory`：Chroma 索引落盘目录。
- `embedding`：可注入向量接口，缺省时使用本地 BGE 实现。
- `relevance_threshold`：向量相关性阈值，用于低相关结果过滤。

### PolicyKnowledgeBase.manifest_path（函数/方法）

位置：[rag.py 第 149 行](../../../src/rag/retrieval.py#L149)。

```python
def manifest_path(self) -> Path:
```

返回索引目录下 manifest.json 的路径。该属性只计算路径，不读取文件。

### PolicyKnowledgeBase._source_fingerprint（函数/方法）

位置：[rag.py 第 152 行](../../../src/rag/retrieval.py#L152)。

```python
def _source_fingerprint(self, chunks: list[Document]) -> str:
```

把政策原文、切片标识、向量实现类名与模型名序列化后计算 SHA-256；用来判断已有索引是否对应当前内容和编码配置。

**参数理解**：

- `chunks`：带元信息的知识切片列表。

### PolicyKnowledgeBase._new_store（函数/方法）

位置：[rag.py 第 162 行](../../../src/rag/retrieval.py#L162)。

```python
def _new_store(self) -> Chroma:
```

创建持久化目录，打开固定集合 customer_service_policy，指定余弦距离空间并绑定向量函数；返回 Chroma 客户端。

### PolicyKnowledgeBase.ensure_index（函数/方法）

位置：[rag.py 第 171 行](../../../src/rag/retrieval.py#L171)。

```python
def ensure_index(self, force_rebuild: bool = False) -> int:
```

重新加载切片并计算指纹，读取清单并核对库中切片数量；强制重建或指纹/数量不一致时删除集合、重新向量化写入并保存清单。返回切片数，并更新内存切片缓存。

**参数理解**：

- `force_rebuild`：是否忽略已有指纹并重建索引。

**关键调用导航**：`load_policy_chunks`、`self._source_fingerprint`、`self._new_store`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### PolicyKnowledgeBase._dense_ranking（函数/方法）

位置：[rag.py 第 204 行](../../../src/rag/retrieval.py#L204)。

```python
def _dense_ranking(self, query: str, limit: int) -> list[tuple[Document, float]]:
```

在已初始化的 Chroma 中按语义相似度召回 limit 个文档及相关性分数；没有先建立索引则抛出 RuntimeError。

**参数理解**：

- `query`：待检索的问题文本。
- `limit`：最大记录数、候选数或可选导入订单数，按所在函数区分。

### PolicyKnowledgeBase._lexical_ranking（函数/方法）

位置：[rag.py 第 209 行](../../../src/rag/retrieval.py#L209)。

```python
def _lexical_ranking(self, query: str) -> list[tuple[Document, float]]:
```

给全部政策切片计算查询覆盖率并降序排列；没有切片缓存时抛出 RuntimeError。这是全量扫描和排序。

**参数理解**：

- `query`：待检索的问题文本。

**关键调用导航**：`_lexical_score`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### PolicyKnowledgeBase.search（函数/方法）

位置：[rag.py 第 215 行](../../../src/rag/retrieval.py#L215)。

```python
def search( self, query: str, top_k: int = 3, method: Literal["dense", "lexical", "hybrid"] = "hybrid", apply_relevance_threshold: bool = True, ) -> list[dict[str, Any]]:
```

空问题直接返回空列表；否则确保索引就绪，分别获取向量和词法候选。向量贡献为 1/(10+排名)，混合模式的词法贡献为 min(1,2×覆盖率)/(10+排名)。按融合得分排序；启用阈值时，向量相关性至少 0.50 或词法覆盖率至少 0.30 才保留，最后返回前 top_k 条及来源、分数和两路排名。

**参数理解**：

- `query`：待检索的问题文本。
- `top_k`：返回的最多检索条数。
- `method`：检索策略：dense、lexical 或 hybrid。
- `apply_relevance_threshold`：是否应用相关性过滤。

**关键调用导航**：`self.ensure_index`、`self._dense_ranking`、`self._lexical_ranking`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_policy_knowledge_base（函数/方法）

位置：[rag.py 第 288 行](../../../src/rag/retrieval.py#L288)。

```python
def get_policy_knowledge_base() -> PolicyKnowledgeBase:
```

以 lru_cache(maxsize=1) 缓存一个知识库对象，让同一进程的请求复用模型和 Chroma 客户端；这不是跨进程共享。

## store.py

源码：[src/customer_support/store.py](../../../src/customer_support/store.py)

业务统一分派层，同时实现三笔演示订单的 SQLite 查询、退款规则和幂等建单。

### _use_mysql（函数/方法）

位置：[store.py 第 21 行](../../../src/customer_support/store.py#L21)。

```python
def _use_mysql(db_path: str | Path | None = None) -> bool:
```

仅在没有显式 db_path 且 BUSINESS_DATABASE_TYPE 为 mysql 时选择 MySQL；传入临时数据库路径的演示订单测试仍使用 SQLite。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

### _connect（函数/方法）

位置：[store.py 第 26 行](../../../src/customer_support/store.py#L26)。

```python
def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
```

创建 SQLite 文件所在目录并连接业务库，设置 sqlite3.Row，使查询记录可用字段名访问；调用方负责关闭连接。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

### initialize_database（函数/方法）

位置：[store.py 第 34 行](../../../src/customer_support/store.py#L34)。

```python
def initialize_database(db_path: str | Path | None = None) -> Path:
```

以 IF NOT EXISTS 建立客户、订单和工单表，以 INSERT OR IGNORE 插入一个演示客户和三笔固定订单；提交后返回数据库路径，多次初始化不会重复插入种子。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_order_status（函数/方法）

位置：[store.py 第 88 行](../../../src/customer_support/store.py#L88)。

```python
def get_order_status( order_id: str, phone_last4: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

先按配置分派 MySQL，再按 OL 六位别名分派 Olist；其余走演示 SQLite。用订单号与手机号后四位联查，成功返回订单事实，失败统一返回订单不存在或验证失败，避免通过错误文案区分两者。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_use_mysql`、`is_olist_order_id`、`get_olist_order_status`、`initialize_database`、`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### refund_eligibility（函数/方法）

位置：[store.py 第 134 行](../../../src/customer_support/store.py#L134)。

```python
def refund_eligibility( order_id: str, phone_last4: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

按 MySQL/Olist/演示 SQLite 分派；演示路径先校验订单身份，再依次检查已签收、签收不超过七天、未拆封。返回 eligible 布尔值、理由和订单，不会实际执行退款。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_use_mysql`、`is_olist_order_id`、`olist_refund_eligibility`、`get_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### create_support_ticket（函数/方法）

位置：[store.py 第 185 行](../../../src/customer_support/store.py#L185)。

```python
def create_support_ticket( order_id: str, category: str, summary: str, idempotency_key: str, db_path: str | Path | None = None, ) -> dict[str, Any]:
```

按后端和订单类型分派；演示路径先按幂等键回查，存在则复用，否则验证订单存在、生成 TKT 编号并插入待处理工单。函数不接收手机号，也不负责人工确认，调用它的工具和图负责前置约束。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `category`：工单问题分类。
- `summary`：工单摘要。
- `idempotency_key`：重复请求识别键，数据库唯一约束据此复用工单。
- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`_use_mysql`、`is_olist_order_id`、`create_olist_support_ticket`、`initialize_database`、`_connect`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## tools.py

源码：[src/customer_support/tools.py](../../../src/customer_support/tools.py)

把领域函数包装成四个 LangChain 工具，定义模型可见参数，并在建单前再次验证身份及生成幂等键。

### search_policy_tool（函数/方法）

位置：[tools.py 第 18 行](../../../src/customer_support/tools.py#L18)。

```python
def search_policy_tool(query: str) -> dict:
```

把政策检索注册为模型可调用的 search_policy 工具，输入问题，透传带来源的政策结果。

**参数理解**：

- `query`：待检索的问题文本。

**关键调用导航**：`search_policy`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_order_status_tool（函数/方法）

位置：[tools.py 第 24 行](../../../src/customer_support/tools.py#L24)。

```python
def get_order_status_tool(order_id: str, phone_last4: str) -> dict:
```

把订单查询注册为 get_order_status 工具；订单号与手机号后四位作为结构化参数，由数据层验证。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`get_order_status`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### check_refund_eligibility_tool（函数/方法）

位置：[tools.py 第 30 行](../../../src/customer_support/tools.py#L30)。

```python
def check_refund_eligibility_tool(order_id: str, phone_last4: str) -> dict:
```

将退款资格判断暴露为 check_refund_eligibility，返回规则结论而不执行实际退款。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。

**关键调用导航**：`refund_eligibility`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### create_support_ticket_tool（函数/方法）

位置：[tools.py 第 36 行](../../../src/customer_support/tools.py#L36)。

```python
def create_support_ticket_tool( order_id: str, phone_last4: str, category: str, summary: str, ) -> dict:
```

执行前再次查询订单以验证手机号；校验成功后，将大写订单号、去空白的分类和摘要组合计算 SHA-256，取前 16 位组成 agent- 幂等键，再调用数据层建单。人工确认由图中间件拦截，不在函数内部实现。

**参数理解**：

- `order_id`：订单号；演示数据通常为 ORD1001，Olist 使用 OL 加六位数字。
- `phone_last4`：用于演示身份校验的四位凭据，应作为字符串保留前导零。
- `category`：工单问题分类。
- `summary`：工单摘要。

**关键调用导航**：`get_order_status`、`create_support_ticket`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
