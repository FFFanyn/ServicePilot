"""Policy document parsing and the public knowledge-base search entry point."""

from __future__ import annotations

import os
import logging
from typing import Any

from rag.indexing.documents import POLICY_PATH

logger = logging.getLogger(__name__)


def search_policy(
    query: str, *, evidence_judge=None, evidence_enabled: bool | None = None
) -> dict[str, Any]:
    """Search the persistent vector knowledge base and return the best cited hit."""
    # Local import prevents loading Chroma/FastEmbed when only parsing documents.
    from rag.retrieval import get_policy_knowledge_base

    use_reranker = os.getenv("RAG_RERANK_ENABLED", "false").lower() == "true"
    hits = get_policy_knowledge_base().search(
        query, top_k=2, method="hybrid", use_reranker=use_reranker
    )
    enabled = (
        os.getenv("RAG_EVIDENCE_CHECK_ENABLED", "true").lower() == "true"
        if evidence_enabled is None
        else evidence_enabled
    )
    if enabled:
        from rag.evidence import EvidenceDecision, get_evidence_judge, validate_decision

        try:
            decision = (
                validate_decision((evidence_judge or get_evidence_judge()).judge(query, hits), hits)
                if hits
                else EvidenceDecision(
                    status="insufficient", missing_information="未找到相关政策片段"
                )
            )
        except Exception:
            logger.warning("政策证据判断不可用")
            decision = EvidenceDecision(
                status="unavailable", missing_information="暂时无法完成证据判断"
            )
        supported = [item for item in hits if item["chunk_id"] in decision.supported_chunk_ids]
        if decision.status in {"insufficient", "unavailable"}:
            content = (
                "当前知识库没有足够依据回答该问题。"
                if decision.status == "insufficient"
                else "当前暂时无法可靠判断政策依据，请稍后重试或联系人工客服。"
            )
            return {
                "title": "证据不足" if decision.status == "insufficient" else "判断暂不可用",
                "content": content,
                "source": "",
                "score": 0.0,
                "references": [],
                "evidence_status": decision.status,
                "missing_information": decision.missing_information,
            }
        best = supported[0]
        return {
            "title": best["title"],
            "content": best["content"],
            "source": best["source"],
            "score": best["score"],
            "references": supported,
            "evidence_status": decision.status,
            "missing_information": decision.missing_information,
        }
    if not hits:
        return {
            "title": "未检索到相关政策",
            "content": "当前知识库没有足够相关的内容，建议转人工客服处理。",
            "source": POLICY_PATH.as_posix(),
            "score": 0.0,
            "references": [],
        }
    best = hits[0]
    return {
        "title": best["title"],
        "content": best["content"],
        "source": best["source"],
        "score": best["score"],
        "references": hits,
    }
