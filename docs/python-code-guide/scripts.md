# scripts：Python 源码详解

[返回总索引](README.md)

## 本目录负责什么

离线数据准备、迁移、检索评测、规则验收和运行中服务的检查脚本。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [create_chroma_db.py](../../scripts/create_chroma_db.py) | 上游 PDF/DOCX 员工手册知识库的建库脚本，默认可删除重建旧索引，使用 OpenAI 向量。 | 1 |
| [demo_check.py](../../scripts/demo_check.py) | 向运行中服务发送固定中文场景，检查政策、身份、退款与两轮建单确认。 | 4 |
| [evaluate_agent.py](../../scripts/evaluate_agent.py) | 不调用真实模型，确定性评估意图路由、演示业务规则、统一身份失败响应和顺序幂等。 | 7 |
| [evaluate_rag.py](../../scripts/evaluate_rag.py) | 在标注问题集上比较词法、向量与混合检索的命中、拒答和稳态延迟，输出 JSON 报告。 | 2 |
| [import_olist.py](../../scripts/import_olist.py) | 将八类原始 Olist CSV 整理为带演示订单别名、时间快照字段和演示校验凭据的 SQLite 数据库，并输出质量报告。 | 7 |
| [init_mysql.py](../../scripts/init_mysql.py) | 把 Olist SQLite 快照批量复制到 MySQL，以源文件指纹与迁移历史控制重复执行。 | 11 |
| [verify_deepseek.py](../../scripts/verify_deepseek.py) | 在容器服务上验收 DeepSeek 到订单 MySQL 查询及中文政策 RAG 的完整调用链。 | 3 |
| [verify_local.py](../../scripts/verify_local.py) | 检查三个服务健康和 MySQL 固定数据量，依赖运行中的 Docker Compose 环境。 | 4 |

## 阅读时先掌握的关系

数据路径：import_olist.py 读取原始 CSV → 生成 SQLite 快照和质量报告 → init_mysql.py 复制到 MySQL → 客服数据层查询。

导入时按排序后的订单生成 OL 别名，手机号后四位是匿名 ID 的确定性派生值，时间判断以选中订单最大购买时间为快照。它们都是演示字段，不是实时电商账户数据。

迁移以源 SQLite 整文件哈希识别快照；清空目标 Olist 表后逐批提交，不是整库原子迁移，失败可能留下部分已提交结果。--force 会替换已有 Olist 数据及关联工单。这里只解释原行为，没有在编写文档时运行迁移。

评测范围：evaluate_agent 评估规则与数据层；evaluate_rag 评估检索，不评估模型答案事实性；demo_check/verify_deepseek_docker 才调用运行中模型。字符串包含断言能覆盖固定场景，但易受回答表述影响。verify_docker 的固定行数预期要求全量数据集。

## create_chroma_db.py

源码：[scripts/create_chroma_db.py](../../scripts/create_chroma_db.py)

上游 PDF/DOCX 员工手册知识库的建库脚本，默认可删除重建旧索引，使用 OpenAI 向量。

### create_chroma_db（函数/方法）

位置：[create_chroma_db.py 第 14 行](../../scripts/create_chroma_db.py#L14)。

```python
def create_chroma_db( folder_path: str, db_name: str = "./chroma_db", delete_chroma_db: bool = True, chunk_size: int = 2000, overlap: int = 500, ):
```

模板知识库建库函数：初始化 OpenAIEmbeddings，按 delete_chroma_db 决定是否删除旧目录，只读取 PDF/DOCX，按默认 2000 字、重叠 500 字切片并逐块写 Chroma，返回库对象。使用 ./chroma_db，和电商政策 BGE 索引不同；默认行为会重建旧目录。

**参数理解**：

- `folder_path`：模板 PDF/DOCX 来源文件夹。
- `db_name`：数据库名或模板索引目录，按函数区分。
- `delete_chroma_db`：是否在建库前删除已有索引目录。
- `chunk_size`：文本切片的目标字符长度。
- `overlap`：相邻切片保留的重叠字符数。

**关键调用导航**：`loader.load`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## demo_check.py

源码：[scripts/demo_check.py](../../scripts/demo_check.py)

向运行中服务发送固定中文场景，检查政策、身份、退款与两轮建单确认。

### ask（函数/方法）

位置：[demo_check.py 第 13 行](../../scripts/demo_check.py#L13)。

```python
def ask(message: str, thread_id: str) -> str:
```

通过 httpx POST 本地客服 /invoke，携带指定 thread_id 与固定演示用户，最长等待 180 秒，返回响应 content；同 thread_id 可用于确认恢复。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `thread_id`：会话标识，用于读取与恢复同一图检查点。

### check（函数/方法）

位置：[demo_check.py 第 23 行](../../scripts/demo_check.py#L23)。

```python
def check(name: str, actual: str, expected: str) -> bool:
```

判断响应是否包含一个期望子串，打印通过/失败和必要差异，返回布尔值。

**参数理解**：

- `name`：检查或任务名称。
- `actual`：实际结果。
- `expected`：预期结果。

### check_any（函数/方法）

位置：[demo_check.py 第 33 行](../../scripts/demo_check.py#L33)。

```python
def check_any(name: str, actual: str, expected_options: tuple[str, ...]) -> bool:
```

判断期望短语元组中是否至少一项出现在回答里，兼容多种模型表述；失败打印实际答案。

**参数理解**：

- `name`：检查或任务名称。
- `actual`：实际结果。
- `expected_options`：回答只需命中至少一项的候选短语。

### main（函数/方法）

位置：[demo_check.py 第 44 行](../../scripts/demo_check.py#L44)。

```python
def main() -> int:
```

先检查服务 /health，再验收政策来源、语义表达、发票政策、身份校验和退款规则；最后以同一会话发送建单及确认，汇总九项结果并返回进程状态。依赖已启动服务与模型，固定文案匹配可能受回答措辞影响。

**关键调用导航**：`check`、`ask`、`check_any`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## evaluate_agent.py

源码：[scripts/evaluate_agent.py](../../scripts/evaluate_agent.py)

不调用真实模型，确定性评估意图路由、演示业务规则、统一身份失败响应和顺序幂等。

### _check（函数/方法）

位置：[evaluate_agent.py 第 27 行](../../scripts/evaluate_agent.py#L27)。

```python
def _check(name: str, condition: bool, actual: Any, expected: Any) -> dict[str, Any]:
```

将一次验收的名称、真假条件、实际值和期望值规范为字典，作为后续汇总输入。

**参数理解**：

- `name`：检查或任务名称。
- `condition`：待记录的验收布尔条件。
- `actual`：实际结果。
- `expected`：预期结果。

### evaluate_routing（函数/方法）

位置：[evaluate_agent.py 第 36 行](../../scripts/evaluate_agent.py#L36)。

```python
def evaluate_routing(cases: list[dict[str, Any]]) -> dict[str, Any]:
```

逐条把问题送入确定性意图函数，与 expected_tool 比较，统计用例数、正确数、准确率和错误清单；没有调用真实模型验证自然语言回答。

**参数理解**：

- `cases`：带问题及期望结果的评测用例列表。

**关键调用导航**：`_forced_tool_for_message`、`_check`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### evaluate_business_rules（函数/方法）

位置：[evaluate_agent.py 第 52 行](../../scripts/evaluate_agent.py#L52)。

```python
def evaluate_business_rules(db_path: Path) -> dict[str, Any]:
```

在指定临时库检查订单运输状态、允许退款、超期拒绝和未签收拒绝四种确定性情形，再汇总结果。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`get_order_status`、`refund_eligibility`、`_check`、`_summarize_checks`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### evaluate_security（函数/方法）

位置：[evaluate_agent.py 第 68 行](../../scripts/evaluate_agent.py#L68)。

```python
def evaluate_security(db_path: Path) -> dict[str, Any]:
```

比较错误手机号与不存在订单的响应，检查均不成功且结果完全一致；覆盖的是固定身份失败用例，不代表完整安全审计。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`get_order_status`、`_check`、`_summarize_checks`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### evaluate_idempotency（函数/方法）

位置：[evaluate_agent.py 第 86 行](../../scripts/evaluate_agent.py#L86)。

```python
def evaluate_idempotency(db_path: Path) -> dict[str, Any]:
```

用固定参数和相同幂等键连续建单两次，检查首次非重复、第二次重复且编号一致；它是顺序重复调用测试，不覆盖并发竞争。

**参数理解**：

- `db_path`：可选 SQLite 文件路径；传入临时路径便于隔离测试。

**关键调用导航**：`create_support_ticket`、`_check`、`_summarize_checks`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _summarize_checks（函数/方法）

位置：[evaluate_agent.py 第 109 行](../../scripts/evaluate_agent.py#L109)。

```python
def _summarize_checks(checks: list[dict[str, Any]]) -> dict[str, Any]:
```

聚合布尔检查结果为总数、通过数、准确率和失败项；传入空列表会出现除零，当前调用使用非空固定用例。

**参数理解**：

- `checks`：各项验收结果字典列表。

### main（函数/方法）

位置：[evaluate_agent.py 第 119 行](../../scripts/evaluate_agent.py#L119)。

```python
def main() -> int:
```

读取路由用例，在临时目录初始化演示库并运行路由、业务、安全和幂等四组验收；合并 JSON 报告并打印摘要，全部通过返回 0，否则返回 1。

**关键调用导航**：`parser.parse_args`、`initialize_database`、`evaluate_routing`、`evaluate_business_rules`、`evaluate_security`、`evaluate_idempotency`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## evaluate_rag.py

源码：[scripts/evaluate_rag.py](../../scripts/evaluate_rag.py)

在标注问题集上比较词法、向量与混合检索的命中、拒答和稳态延迟，输出 JSON 报告。

### evaluate（函数/方法）

位置：[evaluate_rag.py 第 22 行](../../scripts/evaluate_rag.py#L22)。

```python
def evaluate( knowledge_base: PolicyKnowledgeBase, cases: list[dict[str, Any]], method: str, ) -> dict[str, Any]:
```

先预热一次检索，再计时逐题召回前三条。正例按章节标题计算 Hit@1、Hit@3、MRR@3，负例以空结果计算拒答准确率；记录平均/P50/P95 延迟、总体准确率及错误。MRR 以正例数量为分母；要求用例非空且正负例都存在，否则索引或除法可能出错。

**参数理解**：

- `knowledge_base`：待评测的政策知识库对象。
- `cases`：带问题及期望结果的评测用例列表。
- `method`：检索策略：dense、lexical 或 hybrid。

**关键调用导航**：`knowledge_base.search`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### main（函数/方法）

位置：[evaluate_rag.py 第 87 行](../../scripts/evaluate_rag.py#L87)。

```python
def main() -> None:
```

解析评测集和报告路径及重建选项，初始化政策索引后分别评估 lexical、dense、hybrid，打印指标并把结果列表写 JSON；此脚本测检索质量而非生成答案质量。

**关键调用导航**：`parser.parse_args`、`knowledge_base.ensure_index`、`evaluate`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## import_olist.py

源码：[scripts/import_olist.py](../../scripts/import_olist.py)

将八类原始 Olist CSV 整理为带演示订单别名、时间快照字段和演示校验凭据的 SQLite 数据库，并输出质量报告。

### _phone_last4（函数/方法）

位置：[import_olist.py 第 45 行](../../scripts/import_olist.py#L45)。

```python
def _phone_last4(customer_unique_id: str) -> str:
```

对匿名 customer_unique_id 做 SHA-256，取前八位转整数后模 10000 并补足四位，生成稳定的演示凭据；并非真实手机号，也不是安全认证凭据生成方案。

**参数理解**：

- `customer_unique_id`：Olist 已匿名化的客户标识。

### _read_csvs（函数/方法）

位置：[import_olist.py 第 51 行](../../scripts/import_olist.py#L51)。

```python
def _read_csvs(source: Path) -> dict[str, pd.DataFrame]:
```

先检查八个必需 CSV 是否齐全，缺失即抛 FileNotFoundError；全部存在后用 pandas 读取为按逻辑名称索引的 DataFrame 字典。

**参数理解**：

- `source`：输入 CSV 目录或源 SQLite 文件，按脚本区分。

### _prepare_frames（函数/方法）

位置：[import_olist.py 第 63 行](../../scripts/import_olist.py#L63)。

```python
def _prepare_frames( frames: dict[str, pd.DataFrame], limit: int | None, ) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
```

按购买时间和原始订单 ID 排序、可选截取订单，生成 OL 六位别名。以选中订单最大购买时间为快照日，计算签收天数、延迟天数及未送达延迟标记，映射中文状态；过滤关联客户/商品/卖家/明细/支付/评价，补类别翻译和演示凭据，返回待入库数据及来源元信息。

**参数理解**：

- `frames`：原始 CSV 读取后的 DataFrame 字典。
- `limit`：最大记录数、候选数或可选导入订单数，按所在函数区分。

### _create_schema（函数/方法）

位置：[import_olist.py 第 187 行](../../scripts/import_olist.py#L187)。

```python
def _create_schema(connection: sqlite3.Connection) -> None:
```

在 SQLite 建立 Olist 客户、订单、商品、卖家、明细、支付、评价、工单和元信息表，声明主键、唯一键和相关外键；不自行导入数据。

**参数理解**：

- `connection`：数据库连接。

### _write_database（函数/方法）

位置：[import_olist.py 第 284 行](../../scripts/import_olist.py#L284)。

```python
def _write_database( database: Path, prepared: dict[str, pd.DataFrame], metadata: dict[str, Any], ) -> None:
```

先删除同名临时库，在临时 SQLite 中启用外键、建表、按批写入 DataFrame 和元信息，创建查询索引并提交关闭；成功后替换目标文件，失败清理临时文件后抛错。它不能把所有外部操作理解为一个大事务。

**参数理解**：

- `database`：输出 SQLite 文件路径。
- `prepared`：已整理、按目标表名组织的 DataFrame 字典。
- `metadata`：数据来源、快照等元信息。

**关键调用导航**：`_create_schema`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _quality_report（函数/方法）

位置：[import_olist.py 第 338 行](../../scripts/import_olist.py#L338)。

```python
def _quality_report( database: Path, prepared: dict[str, pd.DataFrame], ) -> dict[str, Any]:
```

查询各输入表行数、没有父订单的明细数和重复别名数，并选出近期签收/运输中的演示订单，供导入报告核查数据完整性。

**参数理解**：

- `database`：输出 SQLite 文件路径。
- `prepared`：已整理、按目标表名组织的 DataFrame 字典。

### main（函数/方法）

位置：[import_olist.py 第 390 行](../../scripts/import_olist.py#L390)。

```python
def main() -> None:
```

解析输入/输出路径、limit 与 force，拒绝非正数 limit 和未经 force 的目标覆盖；依次读 CSV、准备数据、写库、做质量报告并保存 JSON，打印规模和可用演示订单。

**关键调用导航**：`parser.parse_args`、`_read_csvs`、`_prepare_frames`、`_write_database`、`_quality_report`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## init_mysql.py

源码：[scripts/init_mysql.py](../../scripts/init_mysql.py)

把 Olist SQLite 快照批量复制到 MySQL，以源文件指纹与迁移历史控制重复执行。

### mysql_connection（函数/方法）

位置：[init_mysql.py 第 35 行](../../scripts/init_mysql.py#L35)。

```python
def mysql_connection() -> pymysql.Connection:
```

读取 MYSQL_* 参数连接目标 MySQL，使用字典游标、关闭自动提交和十五秒连接超时。

### source_sha256（函数/方法）

位置：[init_mysql.py 第 49 行](../../scripts/init_mysql.py#L49)。

```python
def source_sha256(path: Path) -> str:
```

按每次一 MiB 分块读取源 SQLite 文件计算 SHA-256，避免一次把整个数据库读入内存；此指纹用于迁移跳过与变更检查。

**参数理解**：

- `path`：输入文件路径或接口路径，具体语义见函数职责。

### schema_statements（函数/方法）

位置：[init_mysql.py 第 57 行](../../scripts/init_mysql.py#L57)。

```python
def schema_statements() -> list[str]:
```

返回 MySQL 建表语句列表，包含演示与 Olist 业务表、migration_history 和 pending_actions 等结构；只构造 SQL 字符串，不执行。

### initialize_schema（函数/方法）

位置：[init_mysql.py 第 248 行](../../scripts/init_mysql.py#L248)。

```python
def initialize_schema(connection: pymysql.Connection) -> None:
```

逐条执行建表语句，再幂等插入演示客户和三笔订单，最后提交；用于保证迁移及演示依赖表存在。

**参数理解**：

- `connection`：数据库连接。

**关键调用导航**：`schema_statements`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### sqlite_columns（函数/方法）

位置：[init_mysql.py 第 274 行](../../scripts/init_mysql.py#L274)。

```python
def sqlite_columns(connection: sqlite3.Connection, table: str) -> list[str]:
```

用 PRAGMA table_info 读取源表列名及其顺序，供 INSERT 精确对应目标列。

**参数理解**：

- `connection`：数据库连接。
- `table`：待查询或迁移的表名。

### row_batches（函数/方法）

位置：[init_mysql.py 第 278 行](../../scripts/init_mysql.py#L278)。

```python
def row_batches( connection: sqlite3.Connection, table: str, batch_size: int, ) -> Iterator[list[tuple[Any, ...]]]:
```

对源表执行 SELECT *，每次 fetchmany(batch_size) 并 yield 元组批次；限制迁移时单批内存占用，而非一次返回所有行。

**参数理解**：

- `connection`：数据库连接。
- `table`：待查询或迁移的表名。
- `batch_size`：每批读写记录数，影响内存占用和提交频率。

### clear_olist_tables（函数/方法）

位置：[init_mysql.py 第 288 行](../../scripts/init_mysql.py#L288)。

```python
def clear_olist_tables(connection: pymysql.Connection) -> None:
```

暂时关闭外键检查，按逆序 TRUNCATE 固定 OLIST_TABLES 清单，再恢复并提交；会清空关联 Olist 工单。TRUNCATE 属于会隐式提交的 DDL，整次迁移不是原子替换。

**参数理解**：

- `connection`：数据库连接。

### copy_table（函数/方法）

位置：[init_mysql.py 第 297 行](../../scripts/init_mysql.py#L297)。

```python
def copy_table( sqlite_connection: sqlite3.Connection, mysql_connection_: pymysql.Connection, table: str, batch_size: int, ) -> int:
```

读取源列生成参数化 INSERT，逐批 executemany 并逐批提交，打印进度并返回复制行数；失败可能已经留有已提交批次。

**参数理解**：

- `sqlite_connection`：迁移源 SQLite 连接。
- `mysql_connection_`：迁移目标 MySQL 连接。
- `table`：待查询或迁移的表名。
- `batch_size`：每批读写记录数，影响内存占用和提交频率。

**关键调用导航**：`sqlite_columns`、`row_batches`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### migrate（函数/方法）

位置：[init_mysql.py 第 317 行](../../scripts/init_mysql.py#L317)。

```python
def migrate(source: Path, force: bool, batch_size: int) -> None:
```

检查源文件并计算指纹，初始化目标结构，查询迁移历史；同指纹非 force 时跳过，已有记录但指纹不同且未 force 时拒绝。需要迁移时清空 Olist 表、逐表复制，再写迁移历史提交，保留演示业务数据。

**参数理解**：

- `source`：输入 CSV 目录或源 SQLite 文件，按脚本区分。
- `force`：是否允许覆盖已有数据或跳过重复迁移保护。
- `batch_size`：每批读写记录数，影响内存占用和提交频率。

**关键调用导航**：`source_sha256`、`mysql_connection`、`initialize_schema`、`clear_olist_tables`、`copy_table`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### parse_args（函数/方法）

位置：[init_mysql.py 第 364 行](../../scripts/init_mysql.py#L364)。

```python
def parse_args() -> argparse.Namespace:
```

定义 --source、--force 和 --batch-size 参数并返回解析结果，默认源为 data/olist_support.db、批量 2000；代码未额外检查 batch-size 必须为正。

**关键调用导航**：`parser.parse_args`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### main（函数/方法）

位置：[init_mysql.py 第 381 行](../../scripts/init_mysql.py#L381)。

```python
def main() -> None:
```

解析命令行后调用 migrate，失败向标准错误输出说明再重新抛异常，使进程以失败状态结束。

**关键调用导航**：`parse_args`、`migrate`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## verify_deepseek.py

源码：[scripts/verify_deepseek.py](../../scripts/verify_deepseek.py)

在容器服务上验收 DeepSeek 到订单 MySQL 查询及中文政策 RAG 的完整调用链。

### ask（函数/方法）

位置：[verify_deepseek.py 第 13 行](../../scripts/verify_deepseek.py#L13)。

```python
def ask(message: str, scenario: str) -> str:
```

用标准库构造 UTF-8 JSON 请求到本地客服接口；每次生成独立会话并设置固定验收用户，最长等待三百秒后返回 content。

**参数理解**：

- `message`：本次用户消息或待处理消息对象，具体类型见签名。
- `scenario`：验收场景标识，用来组成隔离会话。

### check（函数/方法）

位置：[verify_deepseek.py 第 32 行](../../scripts/verify_deepseek.py#L32)。

```python
def check(name: str, answer: str, expected_terms: tuple[str, ...]) -> bool:
```

要求所有 expected_terms 同时出现在回答中，打印结果及完整回答并返回布尔值；与 demo_check 的 check_any 条件不同。

**参数理解**：

- `name`：检查或任务名称。
- `expected_terms`：回答必须同时包含的所有关键词。

### main（函数/方法）

位置：[verify_deepseek.py 第 40 行](../../scripts/verify_deepseek.py#L40)。

```python
def main() -> int:
```

分别查询一笔 Olist 物流订单和退款政策，检查业务关键词与来源路径，验收模型工具调用到 MySQL/RAG 的运行链路，全部通过返回 0。

**关键调用导航**：`ask`、`check`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## verify_local.py

源码：[scripts/verify_local.py](../../scripts/verify_local.py)

检查三个服务健康和 MySQL 固定数据量，依赖运行中的 Docker Compose 环境。

### http_json（函数/方法）

位置：[verify_local.py 第 11 行](../../scripts/verify_local.py#L11)。

```python
def http_json(url: str) -> dict:
```

用 urllib 以十秒超时 GET URL，读取 UTF-8 响应并解析 JSON，错误由调用方捕获。

**参数理解**：

- `url`：请求目标 URL。

### mysql_scalar（函数/方法）

位置：[verify_local.py 第 16 行](../../scripts/verify_local.py#L16)。

```python
def mysql_scalar(sql: str) -> str:
```

通过 docker compose exec -T mysql 运行容器 MySQL 命令，将 SQL 作为位置参数传给 shell；获取无表头的标量文本供数据量校验。会连接运行中容器，不是本地 SQLite 查询。

**参数理解**：

- `sql`：交给容器 MySQL 客户端执行的 SQL。

### check（函数/方法）

位置：[verify_local.py 第 39 行](../../scripts/verify_local.py#L39)。

```python
def check(name: str, condition: bool, detail: str) -> bool:
```

打印带细节的验收结果并原样返回 condition。

**参数理解**：

- `name`：检查或任务名称。
- `condition`：待记录的验收布尔条件。
- `detail`：验收输出的辅助说明。

### main（函数/方法）

位置：[verify_local.py 第 44 行](../../scripts/verify_local.py#L44)。

```python
def main() -> int:
```

检查 FastAPI/MySQL 就绪、聊天页面和只读浏览器健康接口，再查 MySQL 订单与明细数量并对固定全量预期比较；各组异常记为失败，汇总并以 0/1 表示是否全部通过。

**关键调用导航**：`http_json`、`check`、`mysql_scalar`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
