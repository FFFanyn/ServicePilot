# 订单与售后只读 MCP 服务

本项目通过本机 stdio MCP 服务提供三个只读工具：`get_order_status`、`get_logistics_status` 和 `check_refund_eligibility`。客服 Agent 启动时发现工具；启用 MCP 后，这三个工具替换对应的本地订单查询和退款判断工具，政策与工单工具仍在本地。三个工具复用现有订单校验和业务规则，需提供订单号及手机号后四位。

在 `.env` 中设置：

```dotenv
MCP_ORDERS_ENABLED=true
```

重启后端使配置生效。默认关闭以便未使用 MCP 的环境运行；新开关未设置时兼容旧 `MCP_LOGISTICS_ENABLED`，新开关优先。启用后工具发现失败将阻止客服 Agent 加载，不会悄悄切换为其他实现。子进程由 MCP 客户端通过 stdio 创建，不需要额外暴露网络端口；客户端单次 MCP 读取超时为 10 秒，发现工具总等待上限为 15 秒。此超时不保证终止子进程内正在进行的同步数据库操作。一个服务定义不意味着进程始终常驻。

三个工具复用现有订单和退款规则，订单不存在和手机号不匹配使用相同响应；物流工具只返回需要的字段。查询依赖出错时返回固定的不可用消息，日志仅记录异常类型。工具调用结果经过现有追踪中间件；单个 MCP 文本块中的 JSON 结果可分类为成功、业务失败或不可用。

`ToolPolicy` 中的设置仍只是策略声明，尚未作为统一的超时或重试机制执行；MCP 的会话读取超时由 MCP 客户端独立设置。工单写入仍由原有工具执行，不通过 MCP，也不增加重试。

本地隔离测试使用临时 SQLite 和模拟模型，不访问真实工单：

```bash
python -m pytest tests/integration/test_logistics_mcp.py --run-integration -q
```
