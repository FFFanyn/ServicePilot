# 客服系统模块边界与回归方法

## 请求处理路径

1. [服务入口](../src/api/app.py)负责应用生命周期、鉴权、会话锁、调用与流式响应。[数据库路由](../src/api/routes/database.py)提供就绪检查与只读查询。
2. [客服图](../src/agents/customer_agent.py)装配模型、工具和中间件。模型配置位于 [DeepSeek 适配器](../src/infrastructure/llm/deepseek.py)，提示词位于 [prompts](../src/agents/prompts/)。
3. [多意图控制器](../src/orchestration/controller.py)恢复未完成的计划。首轮无依赖查询优先使用[规则规划器](../src/orchestration/planner.py)，需要上下文或条件推理时可调用结构化模型。单意图由[路由器](../src/orchestration/router.py)处理。
4. [任务模型](../src/orchestration/task_schema.py)限制每次最多五项，[依赖校验](../src/orchestration/dependency_graph.py)拒绝环和不合法的条件。[调度器](../src/orchestration/scheduler.py)每批最多发出四个独立读取，由 LangGraph 工具节点执行。[执行中间件](../src/orchestration/executor.py)隔离单项读取超时和异常。[汇总器](../src/orchestration/aggregator.py)合并结果并保留待补充任务。
5. [工具注册表](../src/tools/)连接知识检索和业务操作。[退款规则](../src/domain/refund/rules.py)统一判断时间窗口及商品状态，保留不同数据源的字段约定。工单独立调度，保留身份核验、人工审批与幂等约束。
6. [记忆模块](../src/memory/)负责会话状态与上下文。[基础设施](../src/infrastructure/)提供仓储、数据库连接、Redis 锁和 MCP 客户端。[追踪模块](../src/observability/tracing.py)关联请求与工具事件。

## 兼容性

旧模块通过导入别名共享新模块对象。旧启动脚本直接运行新入口，避免重复构建客服图。工具日志继续使用 `agents.tool_trace_middleware`。新增业务代码应直接引用新模块。

[数据集索引](../evaluation/datasets/README.md)与[报告索引](../evaluation/reports/README.md)保留历史文件路径。评测实现位于 `evaluation/benchmarks`，评分与配对比较位于 `evaluation/metrics`，`scripts/` 下原命令仍有效。

## 回归方法

在项目根目录激活虚拟环境。常规回归运行 `python -m pytest -q`。项目配置使用独立模块导入模式，确保两个同名端到端测试文件都能收集。

完整回归需要可用的 MySQL、Redis、MCP 依赖及真实模型密钥。使用测试环境配置启动 `python src/run_service.py`，在另一终端执行以下命令。真实模型请求会产生费用。

```bash
AGENT_URL=http://127.0.0.1:8080 python -m pytest --run-integration -q -rs
python scripts/evaluate_agent.py --report evaluation/reports/business.json
```

真实模型端到端测试覆盖直接调用和 Streamlit 流式调用。若需测量多意图成功率、延迟和 Token，须另行执行[固定数据集对照评测](../evaluation/reports/README.md)。
