# src/memory：Python 源码详解

[返回总索引](../README.md)

## 本目录负责什么

LangGraph 对话检查点和长期记忆存储的初始化。这里的数据库配置与业务订单数据库配置相互独立。

本页只讲本目录直接包含的 Python 文件；子目录在总索引中各有独立文档。说明以 2026-11-26 工作区源码为准。

## 文件导航

| 文件 | 职责 | 函数/方法数 |
| --- | --- | ---: |
| [__init__.py](../../../src/memory/__init__.py) | 检查点和长期 Store 的后端选择入口，提供两种初始化上下文管理器。 | 2 |
| [mongodb.py](../../../src/memory/mongodb.py) | MongoDB 检查点配置和异步外观包装，把同步连接工作移入线程。 | 8 |
| [postgres.py](../../../src/memory/postgres.py) | PostgreSQL 检查点与长期 Store 的配置验证、独立连接池和生命周期。 | 4 |
| [sqlite.py](../../../src/memory/sqlite.py) | SQLite 异步检查点及内存长期 Store 适配；二者持久性不同。 | 6 |

## 阅读时先掌握的关系

检查点保存会话执行状态，支持历史与中断恢复；Store 保存跨会话信息，使用用户命名空间。二者也不同于 customer_support 下的订单与工单业务数据库。

SQLite 模式：检查点可持久化，长期 Store 在内存。PostgreSQL 模式：两者均有数据库实现且使用独立连接池。Mongo 模式：只有检查点使用 Mongo，长期 Store 仍回退内存。

所有初始化函数返回上下文管理器；服务 lifespan 进入上下文并注入图。不能把返回一个管理器误认为已经完成连接与建表。

## __init__.py

源码：[src/memory/__init__.py](../../../src/memory/__init__.py)

检查点和长期 Store 的后端选择入口，提供两种初始化上下文管理器。

**公开导出**：

```python
__all__ = ["initialize_database", "initialize_store"]
```

### initialize_database（函数/方法）

位置：[__init__.py 第 13 行](../../../src/memory/__init__.py#L13)。

```python
def initialize_database() -> AbstractAsyncContextManager[ AsyncSqliteSaver | AsyncPostgresSaver | MongoDBSaver ]:
```

依据 DATABASE_TYPE 选择 PostgreSQL、MongoDB 或默认 SQLite 的检查点上下文管理器；返回管理器，不在这里执行图调用。

**关键调用导航**：`get_postgres_saver`、`get_mongo_saver`、`get_sqlite_saver`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### initialize_store（函数/方法）

位置：[__init__.py 第 28 行](../../../src/memory/__init__.py#L28)。

```python
def initialize_store():
```

仅 PostgreSQL 使用持久化 AsyncPostgresStore；其余包括 Mongo 模式均回退内存 Store，不能认为配置 Mongo 就自动获得持久化长期记忆。

**关键调用导航**：`get_postgres_store`、`get_sqlite_store`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## mongodb.py

源码：[src/memory/mongodb.py](../../../src/memory/mongodb.py)

MongoDB 检查点配置和异步外观包装，把同步连接工作移入线程。

### _has_auth_credentials（函数/方法）

位置：[mongodb.py 第 14 行](../../../src/memory/mongodb.py#L14)。

```python
def _has_auth_credentials() -> bool:
```

检查用户、密码、认证库三项是否全部配置；一项都没有返回 False，全部具备返回 True，只配部分则抛 ValueError。

### validate_mongo_config（函数/方法）

位置：[mongodb.py 第 24 行](../../../src/memory/mongodb.py#L24)。

```python
def validate_mongo_config() -> None:
```

检查主机、端口和数据库必填项，并调用认证完整性检查；缺项直接抛 ValueError。

**关键调用导航**：`_has_auth_credentials`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_mongo_connection_string（函数/方法）

位置：[mongodb.py 第 40 行](../../../src/memory/mongodb.py#L40)。

```python
def get_mongo_connection_string() -> str:
```

根据是否启用认证组装 mongodb URI，密码使用 quote_plus 转义，并按设置追加 TLS 参数。

**关键调用导航**：`_has_auth_credentials`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### _AsyncMongoDBSaver（类）

位置：[mongodb.py 第 59 行](../../../src/memory/mongodb.py#L59)。

```python
class _AsyncMongoDBSaver(AbstractAsyncContextManager[MongoDBSaver]):
```

将同步 MongoDBSaver 包装为异步上下文管理器，把连接/索引创建与关闭移出事件循环线程。

**本类方法**：`__init__`、`__aenter__`、`__aexit__`，逐项见后文。

### _AsyncMongoDBSaver.__init__（函数/方法）

位置：[mongodb.py 第 66 行](../../../src/memory/mongodb.py#L66)。

```python
def __init__(self, conn_string: str, db_name: str):
```

保存连接串和数据库名，初始检查点保存器为空，不立即连接。

**参数理解**：

- `conn_string`：数据库连接字符串。
- `db_name`：数据库名或模板索引目录，按函数区分。

### _AsyncMongoDBSaver.__aenter__（函数/方法）

位置：[mongodb.py 第 71 行](../../../src/memory/mongodb.py#L71)。

```python
async def __aenter__(self) -> MongoDBSaver:
```

使用 asyncio.to_thread 执行内部同步连接函数，保存并返回 MongoDBSaver。

### _AsyncMongoDBSaver.__aenter__._connect（函数/方法）

位置：[mongodb.py 第 72 行](../../../src/memory/mongodb.py#L72)。

```python
def _connect() -> MongoDBSaver:
```

在线程中创建 MongoClient 和指定数据库的 MongoDBSaver，避免同步建索引阻塞异步服务。

### _AsyncMongoDBSaver.__aexit__（函数/方法）

位置：[mongodb.py 第 79 行](../../../src/memory/mongodb.py#L79)。

```python
async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
```

如果保存器已创建，就在线程中执行 close 释放同步客户端资源。

**参数理解**：

- `exc_type`：上下文退出时的异常类型。
- `exc_val`：上下文退出时的异常值。
- `exc_tb`：上下文退出时的异常回溯。

### get_mongo_saver（函数/方法）

位置：[mongodb.py 第 84 行](../../../src/memory/mongodb.py#L84)。

```python
def get_mongo_saver() -> AbstractAsyncContextManager[MongoDBSaver]:
```

先校验配置与数据库名，再返回 Mongo 异步包装器；实际连接发生在进入上下文时。

**关键调用导航**：`validate_mongo_config`、`get_mongo_connection_string`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## postgres.py

源码：[src/memory/postgres.py](../../../src/memory/postgres.py)

PostgreSQL 检查点与长期 Store 的配置验证、独立连接池和生命周期。

### validate_postgres_config（函数/方法）

位置：[postgres.py 第 14 行](../../../src/memory/postgres.py#L14)。

```python
def validate_postgres_config() -> None:
```

检查用户、密码、主机、端口、数据库配置齐全，并确保连接池最小连接数不超过最大值；失败抛 ValueError。

### get_postgres_connection_string（函数/方法）

位置：[postgres.py 第 40 行](../../../src/memory/postgres.py#L40)。

```python
def get_postgres_connection_string() -> str:
```

从设置拼接 PostgreSQL 连接串，密码不存在时报错；此实现直接拼接密码，没有额外 URL 编码。

### get_postgres_saver（函数/方法）

位置：[postgres.py 第 53 行](../../../src/memory/postgres.py#L53)。

```python
async def get_postgres_saver():
```

校验配置后打开异步连接池，启用 autocommit、字典行和连接检查；创建 AsyncPostgresSaver、setup 后 yield，退出时关闭连接池。

**关键调用导航**：`validate_postgres_config`、`get_postgres_connection_string`、`checkpointer.setup`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

### get_postgres_store（函数/方法）

位置：[postgres.py 第 77 行](../../../src/memory/postgres.py#L77)。

```python
async def get_postgres_store():
```

为长期记忆打开独立异步池并创建 AsyncPostgresStore，setup 后 yield；application_name 以 store 区分于 saver，退出时关闭池。

**关键调用导航**：`validate_postgres_config`、`get_postgres_connection_string`、`store.setup`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。

## sqlite.py

源码：[src/memory/sqlite.py](../../../src/memory/sqlite.py)

SQLite 异步检查点及内存长期 Store 适配；二者持久性不同。

### get_sqlite_saver（函数/方法）

位置：[sqlite.py 第 9 行](../../../src/memory/sqlite.py#L9)。

```python
def get_sqlite_saver() -> AbstractAsyncContextManager[AsyncSqliteSaver]:
```

使用 SQLITE_DB_PATH 返回 AsyncSqliteSaver 的异步上下文管理器，用于按线程保存图检查点。

### AsyncInMemoryStore（类）

位置：[sqlite.py 第 14 行](../../../src/memory/sqlite.py#L14)。

```python
class AsyncInMemoryStore:
```

给 InMemoryStore 提供异步上下文外观，方便与 PostgreSQL 的生命周期接口统一；数据仅存当前进程内存。

**本类方法**：`__init__`、`__aenter__`、`__aexit__`、`setup`，逐项见后文。

### AsyncInMemoryStore.__init__（函数/方法）

位置：[sqlite.py 第 17 行](../../../src/memory/sqlite.py#L17)。

```python
def __init__(self):
```

创建一个新的 InMemoryStore 实例。

### AsyncInMemoryStore.__aenter__（函数/方法）

位置：[sqlite.py 第 20 行](../../../src/memory/sqlite.py#L20)。

```python
async def __aenter__(self):
```

异步上下文进入时返回实际的内存 Store。

### AsyncInMemoryStore.__aexit__（函数/方法）

位置：[sqlite.py 第 23 行](../../../src/memory/sqlite.py#L23)。

```python
async def __aexit__(self, exc_type, exc_val, exc_tb):
```

退出时不做清理；没有持久化或资源关闭工作。

**参数理解**：

- `exc_type`：上下文退出时的异常类型。
- `exc_val`：上下文退出时的异常值。
- `exc_tb`：上下文退出时的异常回溯。

### AsyncInMemoryStore.setup（函数/方法）

位置：[sqlite.py 第 27 行](../../../src/memory/sqlite.py#L27)。

```python
async def setup(self):
```

空异步方法，仅为接口兼容，不建表、不连接数据库。

### get_sqlite_store（函数/方法）

位置：[sqlite.py 第 33 行](../../../src/memory/sqlite.py#L33)。

```python
async def get_sqlite_store():
```

创建包装器并在异步上下文中 yield 内存 Store；SQLite 当前只用于检查点，长期 Store 不是 SQLite 持久化实现。

**关键调用导航**：`store_manager.__aenter__`。该清单按当前函数中的显式调用整理，不包含框架隐式调度。
