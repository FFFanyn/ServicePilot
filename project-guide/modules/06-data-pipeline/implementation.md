# 06 数据管道：实现文档

> 涉及文件：`scripts/import_olist.py`、`scripts/migrate_sqlite_to_mysql.py`、
> `data/evaluation/olist_import_report.json`、`docs/data/olist-dataset.md`
>
> 原理部分见 [principles.md](principles.md)。

## 1. 总体流程

```mermaid
flowchart LR
    CSV["data/raw/olist/*.csv<br/>8 个 Kaggle 原始文件<br/>（不入 Git）"] -->|"import_olist.py<br/>pandas 清洗 + 派生字段"| TMP["olist_support.tmp.db"]
    TMP -->|"全部成功后原子替换"| DB[("data/olist_support.db<br/>SQLite 快照")]
    DB -->|"写出质量报告"| REP["olist_import_report.json"]
    DB -->|"migrate_sqlite_to_mysql.py<br/>（在 Docker 的 mysql_loader 容器中运行）"| MY[("MySQL ecommerce_support")]
    MY --> HIS["migration_history<br/>记录源文件 SHA-256"]
```

两个阶段相互独立：没有 Docker 时，SQLite 快照就能直接为本地 Agent 提供 `OL` 订单查询；
Docker 部署时再把快照迁移进 MySQL。

## 2. 阶段一：`import_olist.py`（CSV → SQLite）

### 2.1 命令行

```bash
python scripts/import_olist.py [--source data/raw/olist] [--database data/olist_support.db]
                               [--report data/evaluation/olist_import_report.json]
                               [--limit N] [--force]
```

- 目标数据库已存在且没有 `--force` 时直接报错，防止误覆盖；
- `--limit` 只导入按时间排序后的前 N 笔订单，便于快速试验。

### 2.2 读取：`_read_csvs`

`REQUIRED_FILES` 列出 8 个文件：customers、orders、order_items、order_payments、order_reviews、products、
sellers、product_category_name_translation。只要缺少一个，就报错并列出缺少的文件名。

### 2.3 转换：`_prepare_frames`（核心）

| 步骤 | 做法 | 产出字段 |
| --- | --- | --- |
| 排序 | 按 `(order_purchase_timestamp, order_id)` 排序 | — |
| 订单别名 | 按排序后的序号生成 `OL000001`…`OL099441` | `order_alias` |
| 快照日 | `snapshot_date = max(下单时间)`，当前为 2018-10-17T17:30:18 | metadata |
| 签收天数 | `snapshot_date - 实际送达时间`，负数置为空 | `days_since_delivery` |
| 延迟天数 | `实际送达 - 预计送达` | `delivery_delay_days` |
| 是否延迟 | 延迟天数 > 0 **或**（未送达、预计送达时间早于快照日、且状态不是取消或缺货） | `is_delivery_late` |
| 中文状态 | `STATUS_ZH` 映射：delivered→已签收、shipped→运输中、canceled→已取消… | `status_zh` |
| 演示尾号 | `sha256(customer_unique_id)` 前 8 位十六进制 → 整数 → `% 10000` → 补零为 4 位 | `demo_phone_last4` |
| 关联裁剪 | 只保留被选中订单关联的客户、明细、商品、卖家、支付、评价 | — |
| 外键替换 | 明细、支付、评价表中的 `order_id` 替换为 `order_alias` | — |
| 类目翻译 | products 左连接 translation 表，得到英文类目 | `product_category_name_english` |
| 评价主键 | 原始 `review_id` 有重复，所以新增自增的 `review_row_id` | `review_row_id` |

原始的 32 位 `order_id` 保留在 `source_order_id` 列（有 UNIQUE 约束），可以追溯到原始数据。

### 2.4 写入：`_create_schema` + `_write_database`

1. 删除可能残留的 `*.tmp.db`；
2. 在临时库中开启 `PRAGMA foreign_keys = ON`，然后**先建表**（显式声明主键、外键、唯一约束、
   `olist_support_tickets` 空表、`dataset_metadata`）；
3. 用 `DataFrame.to_sql(if_exists="append", chunksize=1000)` 写入，**沿用上一步定义的表结构**，
   不让 pandas 自动推断表结构；
4. 写入 metadata（数据来源、许可证、快照日、订单数、尾号说明）；
5. 建立 6 个索引（客户、状态、是否延迟、商品、支付、评价）；
6. `commit` 后 `temporary.replace(database)` **原子替换**；中途出现任何异常都会删除临时库并重新抛出异常。

### 2.5 质量报告：`_quality_report`

| 检查项 | 当前结果 |
| --- | --- |
| 各表行数 | orders 99,441；items 112,650；payments 103,886；reviews 99,224；products 32,951；sellers 3,095；customers 99,441 |
| 孤儿明细（明细找不到对应订单） | 0 |
| 重复订单别名 | 0 |
| 最新的 5 笔已签收或运输中订单 | 打印出来作为演示订单候选 |

报告写入 `data/evaluation/olist_import_report.json`。演示订单示例（来自 `docs/data/olist-dataset.md`）：

| 订单 | 尾号 | 特征 |
| --- | --- | --- |
| `OL099422` | `3623` | 运输中、已超过预计送达时间、评分 1 分 |
| `OL099415` | `4882` | 已签收、电脑配件、评分 5 分 |
| `OL080724` | `0347` | 刚签收（以快照日计算），缺少拆封状态 → 退款需人工审核 |
| `OL099441` | `6192` | 已取消 |

`0347` 是“尾号以 0 开头”的实例，这也是查询时要做补零比较的原因（见 02 模块）。

## 3. 阶段二：`migrate_sqlite_to_mysql.py`（SQLite → MySQL）

### 3.1 命令行

```bash
python scripts/migrate_sqlite_to_mysql.py [--source data/olist_support.db] [--force] [--batch-size 2000]
```

连接参数来自 `MYSQL_HOST/PORT/USER/PASSWORD/DATABASE` 环境变量，与 `mysql_store.py` 一致。

### 3.2 `schema_statements()`：MySQL 表结构

一共 13 张表，全部使用 `CREATE TABLE IF NOT EXISTS`、`InnoDB`、`utf8mb4`：

- 演示业务表：`customers`、`orders`、`support_tickets`；
- Olist 表：`olist_customers`、`olist_orders`、`olist_products`、`olist_sellers`、`olist_order_items`、
  `olist_order_payments`、`olist_order_reviews`、`olist_support_tickets`、`dataset_metadata`；
- 迁移记录：`migration_history(migration_name PK, source_sha256, completed_at)`。

和 SQLite 相比，MySQL 版补充了更多外键（例如 `olist_order_items.product_id → olist_products`、
`seller_id → olist_sellers`）和索引，并为字符串列指定了具体长度（`VARCHAR(16)`、`CHAR(4)` 等）。

`initialize_schema()` 在建表之后写入 3 笔演示订单（`INSERT IGNORE`）。

### 3.3 `migrate()`：幂等迁移

```mermaid
flowchart TD
    A[源文件不存在?] -- 是 --> E1[报错：先运行 import_olist.py]
    A -- 否 --> B["fingerprint = SHA-256(源 .db 文件，按 1MB 分块读取)"]
    B --> C[initialize_schema：建表 + 种子数据]
    C --> D{"migration_history 中<br/>olist_sqlite_snapshot_v1 的记录"}
    D -- "哈希相同 且 无 --force" --> S["跳过：MySQL already contains this snapshot"]
    D -- "哈希不同 且 无 --force" --> E2["报错：快照已变化，需要 --force"]
    D -- "无记录 或 --force" --> F["clear_olist_tables：<br/>关闭外键检查 → 逆序 TRUNCATE → 恢复外键检查"]
    F --> G["按 OLIST_TABLES 顺序 copy_table<br/>（先父表后子表）"]
    G --> H["写入/更新 migration_history<br/>ON DUPLICATE KEY UPDATE"]
```

### 3.4 `copy_table()`：批量复制

```python
columns = PRAGMA table_info(table)                       # 从 SQLite 读取列名
insert_sql = INSERT INTO `table` (`c1`, `c2`, …) VALUES (%s, %s, …)
for batch in row_batches(sqlite, table, batch_size=2000):   # fetchmany 流式读取，不会一次读完
    cursor.executemany(insert_sql, batch); commit           # 每批提交一次
    print 进度
```

表的复制顺序：`olist_customers → products → sellers → orders → order_items → payments → reviews →
support_tickets → dataset_metadata`。父表先写入，外键检查才能通过。

### 3.5 在 Docker 中的位置

`compose.yaml` 中的 `mysql_loader` 服务：

- 复用后端镜像（`Dockerfile.service` 复制了这个脚本）；
- 以只读方式挂载 `./data/olist_support.db:/import/olist_support.db:ro`；
- 等待 `mysql` 服务健康后运行，`restart: "no"`；
- `agent_service` 依赖它的 `service_completed_successfully` 状态，**迁移成功后才会启动服务**。

第二次执行 `docker compose up` 时，由于哈希相同，会直接跳过迁移，几秒内完成。
