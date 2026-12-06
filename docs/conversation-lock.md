# Redis 会话锁

启用 `SESSION_LOCK_ENABLED=true` 后，普通和流式请求在读取检查点或处理确认前，按 `thread_id` 获取 Redis 锁。相同会话的并发请求会被拒绝，不同会话可以并行。没有提供会话编号时，服务先生成编号供锁和本次运行共用；这不会改变工单确认时必须提供原始会话和用户编号的校验。

锁使用随机令牌、`SET NX PX`、30 秒过期时间及约 10 秒续期。续期和释放通过 Lua 原子地检查令牌。续期失败或发现锁已失效时，服务尽力取消当前请求；获取锁时 Redis 不可用则不执行 Agent。普通请求使用 HTTP 409 表示会话忙、503 表示锁不可用；流式响应使用 SSE 错误事件和结束标记。

工单触发人工中断后，当前运行结束并释放锁；用户确认或取消时重新获取同一会话的锁。请求异常、取消和客户端断开时尽力释放，释放失败则等待过期。追踪耗时会包含锁内的追踪写入，但锁等待不属于 Agent 运行追踪。

## 配置

```dotenv
SESSION_LOCK_ENABLED=true
REDIS_URL=redis://127.0.0.1:6379/0
```

未设置开关时默认关闭，以兼容未配置 Redis 的环境；设置为 `true` 后采用失败关闭。修改 `.env` 后重启后端。启动 Redis 可使用 `sudo service redis-server start`，检查连接使用 `redis-cli ping`。

Redis 锁不是数据库事务或审批令牌的替代品。进程暂停、网络分区和同步线程中的业务操作都可能使取消无法立即生效；锁失效后也不能撤销已经发生的写入。工单仍依靠数据库事务、幂等键及审批令牌保障，不应将此单机 Redis 租约视为严格的分布式 fencing 保证。

本地 Redis 集成测试使用随机键：

```bash
python -m pytest tests/integration/test_conversation_lock_redis.py --run-integration -q
```
