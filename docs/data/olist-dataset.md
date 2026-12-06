# Olist匿名真实电商数据

## 数据来源

- 名称：Brazilian E-Commerce Public Dataset by Olist
- 来源：<https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce>
- 许可：CC BY-NC-SA 4.0
- 时间范围：2016—2018年
- 说明：Olist公开的匿名真实商业数据

原始 CSV 通常放在 `data/raw/olist` 或 `data/raw`，可通过 `--source` 指定。

## 数据真实性边界

直接来自原数据：

- 匿名订单和客户ID
- 订单状态与购买、发货、实际送达、预计送达时间
- 商品类别、价格、运费和卖家
- 支付方式、分期数和支付金额
- 评价分数及评论

项目派生字段：

- `OL000001`形式的稳定订单别名，方便演示和口述。
- `demo_phone_last4`由匿名`customer_unique_id`经过SHA-256确定性生成，
  仅用于身份校验演示，不是真实手机号。
- 中文订单状态由原始英文状态映射得到。
- 是否延迟、延迟天数和数据快照日内的签收天数。

模拟数据：

- 商城退款和发票政策。
- 客服工单及其处理状态。
- 商品是否拆封。原数据没有该字段，程序不会伪造；七天内退款会返回“需人工审核”。

## 直接导入 MySQL（默认）

先启动本地 MySQL，并确认已存在 ecommerce_support 数据库。新库执行
uv run python scripts/init_mysql.py 初始化表结构。
脚本不创建、重建或修改表结构，也不需要配置模型 API 密钥。
CSV 可位于 data/raw/olist 或 data/raw；当前目录不同时使用 --source 指定。

在项目根目录的 PowerShell 中运行：

```powershell
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_PORT = "3306"
$env:MYSQL_USER = "support_app"
$env:MYSQL_PASSWORD = "你的数据库密码"
python scripts/import_olist.py --database ecommerce_support
```

也支持项目根目录 .env 中的 MYSQL_* 配置；已有环境变量优先。
--host、--port、--user、--database 可覆盖连接配置。主机运行时应使用
127.0.0.1 和实际监听端口；MYSQL_PORT 默认 3306。

数据量较大时可调整 --batch-size（默认 2000）；--limit 100 表示只导入前
100 笔按购买时间排序的订单及其关联数据，不是每个 CSV 各取 100 行。
--limit 会改变快照日期和数据范围，适合独立测试库。

导入顺序为客户、商品、卖家、订单、明细、支付、评价。缺失值转为 SQL NULL，
四位演示凭据保留前导零。所有批次、元数据、质量校验和导入记录在同一事务中完成，
中途失败回滚，不使用 TRUNCATE 或关闭外键。要求相关表均为 InnoDB。

相同 CSV 内容及 limit 已成功导入、各表行数符合预期时跳过写入。目标表已有数据
而未匹配本次导入记录时，默认拒绝覆盖；确认替换可使用：

```powershell
python scripts/import_olist.py --database ecommerce_support --force
```

--force 只事务性替换七张导入数据表，不清空演示 customers/orders、
support_tickets、pending_actions 或 olist_support_tickets。
已有 Olist 工单时拒绝替换关联订单，防止工单引用的数据被重映射。
dataset_metadata 仅更新本次来源相关键；migration_history 记录
olist_csv_direct_v1。命令成功后输出各表行数、质量检查和演示查询凭据。

脚本仅支持 MySQL，不再生成 SQLite 快照，也不提供 `--backend` 参数。
部署步骤见 [本地运行](../deployment/local-mysql.md)。

## 关系表

| 表 | 作用 |
| --- | --- |
| `olist_customers` | 匿名客户、地区和演示验证后四位 |
| `olist_orders` | 订单状态、时间和物流派生特征 |
| `olist_order_items` | 订单商品明细、价格和运费 |
| `olist_products` | 商品类别和尺寸属性 |
| `olist_sellers` | 匿名卖家与地区 |
| `olist_order_payments` | 支付方式、分期和金额 |
| `olist_order_reviews` | 评分和评论 |
| `olist_support_tickets` | 项目生成的客服工单 |
| `dataset_metadata` | 来源、许可、快照日期和边界说明 |

核心连接关系：

```text
customers 1 ── N orders 1 ── N order_items N ── 1 products
                         ├── N payments
                         ├── N reviews
                         └── N support_tickets
```

## 当前导入结果

- 99,441笔订单
- 112,650条订单商品明细
- 103,886条支付记录
- 99,224条评价记录
- 32,951种商品
- 3,095名匿名卖家
- 孤儿订单明细：0
- 重复订单别名：0

机器可读报告：`evaluation/olist_import_report.json`

## 演示订单

| 订单 | 演示后四位 | 特征 |
| --- | --- | --- |
| `OL099422` | `3623` | 运输中、超过预计送达时间、评分1分 |
| `OL099415` | `4882` | 已签收、电脑配件、评分5分 |
| `OL080724` | `0347` | 快照日内刚签收，但缺少拆封状态，退款需人工审核 |
| `OL099441` | `6192` | 已取消 |
