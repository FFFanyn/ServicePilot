# 政策 RAG 模块

该目录集中维护客服政策问答的检索逻辑，业务工具仍由 `customer_support/tools.py` 注册。

| 文件 | 职责 |
| --- | --- |
| `documents.py` | 读取政策章节并切分为带来源信息的片段 |
| `embeddings.py` | 延迟加载 BGE 向量模型并编码文本 |
| `lexical.py` | 词元处理、BM25 统计和词法排序 |
| `retrieval.py` | 管理 Chroma 索引，编排向量与词法检索、融合及过滤 |
| `policy.py` | 编排检索、可选证据判断并返回政策结果 |
| `rerank.py` | 可选的本地 ONNX 交叉编码器重排 |
| `evidence.py` | 可选的证据充分性判断及结果校验 |

调用链：`customer_support.tools.search_policy_tool` → `rag.policy.search_policy` → `rag.retrieval.PolicyKnowledgeBase.search`。Rerank 由 `RAG_RERANK_ENABLED` 控制，默认关闭；证据判断由 `RAG_EVIDENCE_CHECK_ENABLED` 控制，默认启用。知识文档、Chroma 索引和模型缓存仍位于 `data/`。

从项目根目录运行检索评测：`python scripts/evaluate_rag.py --report evaluation/rag_report_new.json`。添加 `--with-rerank` 可评测重排；证据判断评测详见 `docs/evidence-check.md`。
