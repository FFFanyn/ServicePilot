# Agent 运行追踪

项目为每次进入 Agent 执行阶段的 `/invoke` 和 `/stream` 请求记录运行状态，并在确定性路由器处理用户消息时记录路由事件。输入处理失败、用户回复不明确而在执行前返回的请求不产生运行记录。一次人工确认恢复会生成新的运行编号，同一对话仍使用原有 `thread_id`。

`agent_runs` 保存运行编号、会话编号、Agent、状态和起止时间。状态为 `running`、`completed`、`interrupted`、`failed` 或 `cancelled`；异常只保存类型。进程突然退出时无法保证更新状态，可能留下 `running` 记录。

`agent_run_events` 保存 `route_decision` 和 `tool_call`：前者包含规则判断的意图、候选工具和固定原因，候选工具不代表实际调用；后者记录工具名称、执行状态、业务结果分类 `outcome`、耗时和异常类型。`completed` 仅代表工具正常返回，不代表业务操作成功；错误状态的工具消息和抛出的异常记录为 `error`，取消记录为 `cancelled`。`outcome` 可为 `success`、`business_error`、`partial`、`insufficient_evidence`、`unavailable` 或 `unknown`；异常和取消没有业务结果时为 NULL，旧记录也不会补填。人工确认前和拒绝后不会将工单工具记为成功执行。追踪不记录工具输入输出、检索结果、token 或用户消息，也不能据此完整回放会话。追踪写入失败会记录错误类型，业务请求继续执行；因此记录可能缺失。

MySQL 业务模式默认启用追踪。可设置 `AGENT_TRACE_ENABLED=false` 关闭；其他业务模式默认关闭，显式设为 `true` 时仍须配置可用的 MySQL。初始化表：

```bash
python scripts/init_mysql.py
```

该脚本也会创建其他缺失的业务表，并通过 `INSERT IGNORE` 写入演示数据。查询最近的运行和事件：

如果已有旧版 `agent_run_events` 表，`CREATE TABLE IF NOT EXISTS` 不会修改表结构，需要先执行可重复运行的字段升级脚本：

```bash
python scripts/migrate_trace_tool_events.py
```

```sql
SELECT run_id, thread_id, agent_id, status, started_at, finished_at, error_type
FROM agent_runs ORDER BY started_at DESC LIMIT 20;

SELECT event_id, run_id, event_type, intent, tool_name, status, outcome, duration_ms, error_type, reason, created_at
FROM agent_run_events ORDER BY event_id DESC LIMIT 20;
```

时间统一使用 UTC。流式客户端断开和取消时尽力记录 `cancelled`，极端情况下取消或进程退出仍可能导致记录未完成。修改配置后需重启服务。

工具耗时从工具中间件调用下一层开始测量到返回；`search_policy` 包含政策检索和可能启用的证据判断，因此不能与纯检索延迟直接比较。若进程在工具返回前退出，不会产生该工具的结束事件。
