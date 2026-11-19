# 02 业务数据层：实现文档

> 涉及文件：`src/customer_support/store.py`、`olist_store.py`、`mysql_store.py`、`__init__.py`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 模块职责

为上层（工具和 Mock Agent）提供 **3 个业务函数**，屏蔽“数据在哪个库、属于哪类订单”的差异：

| 函数 | 作用 | 读/写 |
| --- | --- | --- |
| `get_order_status(order_id, phone_last4)` | 身份校验后返回订单信息 | 读 |
| `refund_eligibility(order_id, phone_last4)` | 按演示规则判断能否退款 | 读 |
| `create_support_ticket(order_id, category, summary, idempotency_key)` | 幂等地创建工单 | 写 |

另有 `initialize_database()`（建表 + 写入种子数据），以及 MySQL 专用的健康检查和只读浏览函数。

## 2. 分发逻辑：一个门面，三个实现

`store.py` 是**唯一的入口**。它根据两个条件选择实现：

```mermaid
flowchart TD
    A["store.get_order_status(order_id, phone, db_path=None)"] --> B{"_use_mysql()?<br/>db_path is None 且<br/>BUSINESS_DATABASE_TYPE=mysql"}
    B -- 是 --> M["mysql_store.get_order_status"]
    M --> M1{"is_olist_order_id?"}
    M1 -- 是 --> M2["_get_olist_order<br/>(MySQL olist_* 表)"]
    M1 -- 否 --> M3["_get_demo_order<br/>(MySQL orders 表)"]
    B -- 否 --> C{"is_olist_order_id?<br/>^OL\\d{6}$"}
    C -- 是 --> O["olist_store.get_olist_order_status<br/>(data/olist_support.db)"]
    C -- 否 --> S["本文件 SQLite 实现<br/>(data/customer_support.db)"]
```

要点：

- `_use_mysql(db_path)`（`store.py:21`）：**显式传入 `db_path` 时一定走 SQLite**。这保证测试和
  `evaluate_agent.py` 能用临时库，不会误连 MySQL。
- 订单号格式决定数据来源：`OL` + 6 位数字（`olist_store.py:14`）是 Olist 真实数据，其余按演示订单处理。
- 三处都**在函数内部延迟导入**，不使用 MySQL 时不需要安装或连接 `pymysql`。

## 3. 数据模型

### 3.1 演示数据（SQLite `customer_support.db`，MySQL 中同名表）

```mermaid
erDiagram
    customers ||--o{ orders : places
    orders ||--o{ support_tickets : has
    customers {
        TEXT id PK
        TEXT name
        TEXT phone_last4
    }
    orders {
        TEXT id PK
        TEXT customer_id FK
        TEXT status
        TEXT product_name
        INTEGER delivered_days_ago
        TEXT item_condition
    }
    support_tickets {
        TEXT id PK
        TEXT order_id FK
        TEXT category
        TEXT summary
        TEXT status
        TEXT idempotency_key UK
        TEXT created_at
    }
```

种子数据（`store.py:66`，在 `migrate_sqlite_to_mysql.py` 中也写入了同样的数据）：

| 订单 | 客户 | 状态 | 商品 | 签收天数 | 商品状态 | 设计用途 |
| --- | --- | --- | --- | --- | --- | --- |
| ORD1001 | C001（手机尾号 8821） | 运输中 | 无线耳机 | NULL | 未签收 | 未签收 → 拒绝退款 |
| ORD1002 | C001 | 已签收 | 机械键盘 | 3 | 未拆封 | 规则全部满足 → 允许退款 |
| ORD1003 | C001 | 已签收 | 定制鼠标垫 | 12 | 已拆封 | 超过 7 天 → 拒绝退款 |

使用 `INSERT OR IGNORE`（MySQL 中为 `INSERT IGNORE`），因此重复初始化是安全的。

### 3.2 Olist 数据（`olist_support.db` / MySQL `olist_*` 表）

由 [06 数据管道](../06-data-pipeline/implementation.md) 生成。查询用到的表：

```text
olist_orders(order_alias PK, customer_id FK, status_zh, days_since_delivery,
             delivery_delay_days, is_delivery_late, 各类时间戳…)
olist_customers(customer_id PK, demo_phone_last4, customer_city, customer_state…)
olist_order_items(order_alias, order_item_id, product_id, price, freight_value…)
olist_products(product_id PK, product_category_name, product_category_name_english…)
olist_order_payments(order_alias, payment_sequential, payment_type, payment_value…)
olist_order_reviews(review_row_id PK, order_alias, review_score…)
olist_support_tickets(id PK, order_alias FK, …, idempotency_key UNIQUE)
```

## 4. 订单查询

### 4.1 演示订单（`store.py:88`）

```sql
SELECT o.*, c.phone_last4
FROM orders AS o JOIN customers AS c ON c.id = o.customer_id
WHERE o.id = ? AND c.phone_last4 = ?
```

**订单号和手机尾号放在同一个 WHERE 条件中**：订单不存在和尾号不匹配都会得到 0 行，于是返回同一个错误：

```json
{"ok": false, "error": "未找到订单或验证信息不匹配。",
 "error_code": "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"}
```

调用前会先执行 `initialize_database(db_path)`，保证首次运行时表已经存在。

### 4.2 Olist 订单（`olist_store.py:31`、`mysql_store.py:94`）

用 3 个 CTE（公用表表达式）在一条 SQL 中完成聚合：

| CTE | 聚合内容 |
| --- | --- |
| `item_summary` | 商品类目（`GROUP_CONCAT DISTINCT`，优先英文名）、商品总价、运费合计、件数 |
| `payment_summary` | 支付总额、支付方式 |
| `review_summary` | 平均评分 |

再与 `olist_orders`、`olist_customers` 关联，用 `WHERE order_alias = ? AND 尾号 = ?` 完成身份校验。

尾号比较时两种数据库都做了**补零**：SQLite 用 `printf('%04d', ...)`，MySQL 用 `LPAD(CAST(... AS CHAR), 4, '0')`。
这是一种防御性写法：无论该列实际存的是整数 `123` 还是字符串 `"0123"`，都会统一成 4 位带前导零的字符串再比较，
避免以 0 开头的尾号匹配失败（CSV、pandas 类型推断以及数据库亲和性都可能丢掉前导零）。

返回字段比演示订单更丰富：`item_total`、`freight_total`、`payment_total`、`payment_types`、`purchase_at`、
`delivered_at`、`estimated_delivery_at`、`delivered_days_ago`、`delivery_delay_days`、`is_delivery_late`、
`customer_location`、`review_score`、`data_source`。其中 `item_condition` 固定为
`"未知（原始数据集未提供）"`。

## 5. 退款资格判断

三个实现共享同一套**按顺序短路**的规则：

```mermaid
flowchart TD
    A[查询订单] --> B{ok?}
    B -- 否 --> X[原样返回错误]
    B -- 是 --> C{"status == 已签收?"}
    C -- 否 --> R1["eligible=False<br/>订单尚未签收"]
    C -- 是 --> D{"delivered_days_ago<br/>非空且 ≤ 7?"}
    D -- 否 --> R2["eligible=False<br/>超过 7 天"]
    D -- 是 --> E{"Olist 订单?"}
    E -- 是 --> R3["eligible=None<br/>requires_manual_review=True<br/>数据集没有拆封字段"]
    E -- 否 --> F{"item_condition == 未拆封?"}
    F -- 否 --> R4["eligible=False<br/>已拆封"]
    F -- 是 --> R5["eligible=True"]
```

返回结构统一为 `{ok, eligible, reason, order}`；MySQL 版和 Olist 版还多一个 `requires_manual_review`。
`eligible` 有**三个取值**：`True` / `False` / `None`（不确定，需要人工审核）。

> 各实现的 `reason` 文案略有不同（例如 SQLite 版写“7 天的无理由退货期限”，Olist 版写“以数据集快照日计算”），
> 规则本身一致。

## 6. 工单创建（幂等）

### 6.1 SQLite 版（`store.py:185`）

```text
1. SELECT … WHERE idempotency_key = ?   → 已存在：返回原工单，duplicate=True
2. SELECT id FROM orders WHERE id = ?   → 不存在：返回错误
3. ticket_id = "TKT-" + uuid4 前 8 位大写
4. INSERT（status='待处理'，created_at=UTC ISO 时间）→ commit
5. 返回 {ok, ticket_id, status, duplicate=False}
```

Olist 版（`olist_store.py:175`）流程相同，前缀为 `OTK-`，写入 `olist_support_tickets`。

### 6.2 MySQL 版（`mysql_store.py:311`）多了并发兜底

```python
try:
    INSERT …; commit
except pymysql.err.IntegrityError:      # 并发请求抢先插入了相同的幂等键
    rollback
    重新 SELECT 该幂等键 → 返回原工单 duplicate=True
```

此外它通过 `is_olist` 动态选择表名和列名（`support_tickets.order_id` 或 `olist_support_tickets.order_alias`）。
表名来自代码中的固定集合，不来自用户输入，因此 f-string 拼接是安全的；用户提供的值仍然全部使用参数化查询。

### 6.3 注意：工单函数本身不做身份校验

`create_support_ticket` 只检查订单是否存在。**身份校验由调用方负责**：

- Qwen 工具 `create_support_ticket_tool` 在建单前先调用 `get_order_status` 校验（`tools.py:43`）；
- Mock Agent 在进入“待确认”状态前先校验（`customer_support_mock.py:88`）。

## 7. MySQL 专用功能（`mysql_store.py`）

| 函数 | 用途 |
| --- | --- |
| `_connect()` | 每次调用都新建短连接；参数取自 `MYSQL_*` 环境变量；`utf8mb4`、`DictCursor`、关闭自动提交、超时 10 秒 |
| `database_healthcheck()` | `SELECT COUNT(*) FROM olist_orders`，供 `/ready` 使用 |
| `list_database_tables()` | 查询 `information_schema.tables` 获取表名列表 |
| `browse_database_table(table, limit, offset, order_alias)` | 只读分页浏览，供 `mysql_browser.py` 使用 |
| `_created_at_for_display()` | 把工单的 UTC 时间转换为北京时间显示；兼容不带时区的旧数据和 `Z` 后缀 |

`browse_database_table` 的安全措施：

1. 表名必须匹配 `^[a-zA-Z0-9_]+$`；
2. 表名必须出现在 `information_schema` 返回的真实表名列表中（白名单）；
3. `limit` 限制在 1~100，`offset ≥ 0`；
4. 只执行 `SELECT`，不接受任意 SQL。

## 8. 对外导出（`customer_support/__init__.py`）

```python
from customer_support.store import create_support_ticket, get_order_status,
                                   initialize_database, refund_eligibility
```

上层只依赖 `store`，不直接导入 `olist_store` 或 `mysql_store`。

## 9. 相关测试

| 测试文件 | 覆盖内容 |
| --- | --- |
| `tests/customer_support/test_store.py` | MySQL 分发、种子数据与身份校验、退款正反例、幂等 |
| `tests/customer_support/test_olist_store.py` | 用小型 Olist 库测试查询、身份校验、`eligible=None`、幂等、`OL` 前缀分发 |
| `tests/customer_support/test_mysql_store.py` | UTC → 北京时间转换的三种输入 |
