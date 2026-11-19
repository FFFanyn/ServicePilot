# v2 → ecommerce-support-agent 移植路线（面向 AI 应用 + 后端实习）

## 0. 现状对比

| 维度 | ecommerce-support-agent（当前） | enterprise-customer-service-agent-v2 |
| --- | --- | --- |
| 骨架 | fork 自 agent-service-toolkit，LangGraph `create_agent` + 中间件 | 自研 FastAPI 分层（api/services/domain/infrastructure）+ 手写 LangGraph 图 |
| 数据 | MySQL（Olist 真实数据，99k 订单）、SQLite checkpoint | MySQL + Alembic 迁移，PG checkpoint |
| RAG | Chroma + BGE + 词法/向量混合，**有 72 条评测数字** | 向量 + BM25 + RRF + Rerank + 知识版本生命周期 |
| 写操作安全 | HITL + 幂等键（工单） | 持久化 PendingAction + 审批 JWT(jti) + 调用上下文 HMAC + 独立 MCP 服务 |
| 后端工程 | 单进程服务，无多租户、无限流/锁、无指标 | 租户隔离、Redis 锁/语义缓存、Prometheus/OTel、成本治理 |
| 优势 | **真实数据 + 可复现评测 + Docker 一键** | 架构深度、后端工程味更重 |

**结论**：当前项目的短板是"后端工程深度"与"可观测/可靠性"，v2 恰好补这块；而 v2 缺的"评测数字、真实数据"你已有。移植目标是把两者合成：**保留你的评测与数据优势，把 v2 的后端治理能力以"够用且能讲清楚"的规模搬过来**。

## 1. 推荐移植清单（按 性价比 排序）

### P0：必做（简历最有说服力，每项约 2–4 天）

1. **PendingAction 持久化确认 + 审批令牌**（`services/confirmation_service.py`、`infrastructure/mcp/approval.py`）
   - 现状只有 LangGraph 内存级 HITL；移植后：写操作先落库 `pending_actions`（TTL、状态机 pending/approved/rejected/expired/executed、幂等键唯一索引），审批后签发短期 JWT（绑定 tenant/user/tool/confirmation_id/jti），执行端校验并用 jti 防重放。
   - 简历话术：*"设计写操作两阶段提交：持久化待确认动作 + 单次有效审批令牌 + 幂等键，防止重复执行与令牌重放"*。
   - 改动点：新增 `src/customer_support/confirmation.py`、MySQL 表、`/confirmations` 路由；`create_support_ticket` 改为走该流程。
2. **后端分层 + Alembic 迁移 + 异步 SQLAlchemy**（`migrations/`、`infrastructure/db/`）
   - 把 `mysql_store.py` 里手写 SQL / 建表脚本替换为 ORM + 版本化迁移。实习面试后端岗必问。
3. **可观测性：Prometheus 指标 + 结构化日志 + trace_id 中间件**（`observability/metrics.py`、`core/middleware.py`）
   - 指标：请求延迟、工具调用成功率、检索延迟、HIL 决策数。docker-compose 加 prometheus + grafana。
   - 比完整 OTel/Tempo 轻很多，先做指标 + request-id 即可。
4. **Agent 运行链路追踪（Trace）落库**（`services/trace_service.py`、`domain/trace.py`）
   - 每轮记录：路由决策、检索命中、工具入参出参、耗时、token。配合你的评测可做"失败案例回放"。

### P1：强烈建议（拉开差距）

5. **检索增强：RRF 融合 + Rerank + 查询改写**（`rag_service.py`、`question_rewrite_service.py`、`rerank/`）
   - 你已有加权 hybrid，改为 RRF 并加可选 reranker（bge-reranker），**用现有 72 条评测集做消融**（lexical/dense/hybrid/RRF/+rerank），这是最强的"有数据"故事。
   - 多轮指代改写（"它能退吗"→补全订单/商品）用评测集新增多轮子集验证。
6. **确定性问题路由器**（`services/question_router.py`）
   - 你已有 `_forced_tool_for_message` 的雏形；升级为独立 `QuestionRouter`（realtime_tool / policy / chitchat / handoff），返回结构化 `RouteDecision`，可单测，并作为 RAG 的 document_type 过滤。
7. **Redis 会话分布式锁 + 幂等**（`distributed_lock.py`）
   - 解决同一会话并发请求导致重复写/状态错乱。小而完整：带续期的 SET NX + Lua 释放。
8. **语义缓存（带安全约束）**（`redis_semantic_cache.py`）
   - 亮点不是缓存本身，而是 `SemanticCacheContext.is_reusable()`：订单/物流/实时/工具依赖答案**禁止**缓存。只缓存政策类问答，并量化命中率与延迟收益。

### P2：时间充足再做

9. **成本治理**（`cost_governance_service.py`）：按日 token 预算做模型/top_k/历史窗口降级。逻辑简单，讲得清。
10. **转人工队列**（`human_support_service.py`）：你已有工单，可扩展为"坐席接管 → 结论回写 → Agent 恢复"。
11. **知识库生命周期**（`knowledge_lifecycle_service.py`、`markdown_chunker.py`）：文档版本/内容哈希/增量重建索引。
12. **长期记忆**（`long_term_memory_service.py`）：含敏感字段过滤、TTL。

### 不建议移植（性价比低 / 面试难自圆其说）

- **独立 MCP 售后服务 + 服务JWT + 调用上下文HMAC 三层鉴权**：完整搬会让项目膨胀。折中：只做 P0-1 的审批令牌，MCP 作为可选"工具协议化"小演示。
- **Qdrant/Milvus/OpenSearch 全家桶**：你有 Chroma，换成多套基础设施只增加运维负担。如要体现，选**一个**（例如 OpenSearch BM25 取代手写词法）。
- **多租户分级**：电商单店场景强加租户概念不自然。保留 `tenant_id` 字段做数据隔离即可。
- **Planner + ReAct 多步规划**（`planner_service.py` 583 行）：复杂且你的 4 工具场景不需要，避免"为了复杂而复杂"。

## 2. 建议里程碑（约 4–5 周）

| 周 | 内容 | 产出（可写进简历的数字） |
| --- | --- | --- |
| 1 | ORM + Alembic；PendingAction 表与状态机 | 迁移版本数、状态机测试 |
| 2 | 审批 JWT + jti 防重放 + 幂等；并发/重放安全测试 | "N 条安全用例通过，重放攻击被拒" |
| 3 | Prometheus 指标 + trace 落库 + Grafana 面板截图 | 面板截图、P95 延迟 |
| 4 | RRF + rerank + 改写，扩评测集做消融 | Hit@1 / MRR 前后对比 |
| 5 | Redis 锁 + 语义缓存（带安全约束）；压测 | 缓存命中率、QPS/延迟对比（locust/k6） |

## 3. 移植原则

1. **不要整文件复制**：v2 约 1.4 万行，你要能逐行讲清。每个模块按你项目的数据模型重写，保留思路，裁剪多租户/多后端抽象。
2. **每个新能力配一个可量化结果**：评测数字、压测、测试数。这是你比"又一个 RAG Demo"强的地方。
3. **保持诚实边界**：README 已声明"本地学习项目，非生产"，新增内容同样只写实测数字。面试会追问，写进简历的每一条都要能现场演示。
4. **保持离线 Mock 可运行**：新功能都要在无 API Key 下可测，CI 才稳定。
5. **License / 出处**：两个都是你的代码，但 ecommerce 项目基于开源模板，README 继续注明出处。

## 4. 简历 bullet 草案（完成 P0+P1 后）

- 基于 LangGraph + FastAPI + MySQL 构建电商客服 Agent，设计写操作"持久化待确认动作 → 单次审批 JWT → 幂等执行"链路，通过重放/并发测试验证无重复写入。
- 实现 BM25+向量 RRF 融合、Rerank 与多轮查询改写，在 72 条评测集上 Hit@1 由 93.75% 提升至 X%，越界拒答 100%。
- 引入 Prometheus 指标与请求级 Trace 落库，定位工具调用失败与检索慢查询；Redis 分布式锁避免同会话并发冲突；对政策问答加语义缓存，命中率 X%，P95 延迟降低 Y%（订单类实时答案明确排除缓存）。
- 使用 Alembic 管理 schema 版本，Docker Compose 编排 MySQL/Redis/API/Prometheus/Grafana。

（X、Y 须以实测为准。）

## 5. 下一步

建议先从 **P0-1（PendingAction + 审批令牌）** 开始：改动面小、与现有 HITL 直接衔接、面试讲述价值最高。
