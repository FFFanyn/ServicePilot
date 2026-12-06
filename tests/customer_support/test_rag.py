from __future__ import annotations

import hashlib
from pathlib import Path

from langchain_core.embeddings import Embeddings

from rag.documents import load_policy_chunks, load_policy_sections
from rag.lexical import _bm25_tokens
from rag.retrieval import PolicyKnowledgeBase


class HashEmbeddings(Embeddings):
    """Small deterministic test double; real code uses BGE Chinese embeddings."""

    dimensions = 32

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for index in range(max(1, len(text) - 1)):
            token = text[index : index + 2]
            bucket = int(hashlib.sha1(token.encode()).hexdigest()[:8], 16)
            vector[bucket % self.dimensions] += 1.0
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def test_policy_markdown_is_parsed_and_chunked():
    sections = load_policy_sections()
    chunks = load_policy_chunks()

    assert [section.title for section in sections] == [
        "七天无理由退款",
        "特殊商品退换限制",
        "退款到账时效",
        "换货与缺件补发",
        "订单取消",
        "物流时效与轨迹",
        "物流异常",
        "收货地址修改",
        "商品保修",
        "维修申请与进度",
        "发票服务",
        "支付与重复扣款",
        "优惠券与促销",
        "账户与隐私",
        "客服升级与工单",
        "投诉与服务时效",
    ]
    assert len(chunks) >= len(sections)
    assert chunks[0].metadata["source"].endswith("customer_service_policy.md")


def test_hybrid_search_returns_cited_policy(tmp_path: Path):
    knowledge_base = PolicyKnowledgeBase(
        persist_directory=tmp_path / "chroma",
        embedding=HashEmbeddings(),
    )

    hits = knowledge_base.search("电子产品进水了还能保修吗", top_k=2)

    assert hits[0]["title"] == "商品保修"
    assert "进水" in hits[0]["content"]
    assert hits[0]["dense_rank"] is not None
    assert hits[0]["lexical_rank"] is not None


def test_index_is_reused_when_policy_does_not_change(tmp_path: Path):
    knowledge_base = PolicyKnowledgeBase(
        persist_directory=tmp_path / "chroma",
        embedding=HashEmbeddings(),
    )

    first_count = knowledge_base.ensure_index()
    manifest_before = knowledge_base.manifest_path.read_text(encoding="utf-8")
    second_count = knowledge_base.ensure_index()

    assert first_count == second_count == len(load_policy_chunks())
    assert knowledge_base.manifest_path.read_text(encoding="utf-8") == manifest_before


def test_dense_search_can_reject_unrelated_question(tmp_path: Path):
    knowledge_base = PolicyKnowledgeBase(
        persist_directory=tmp_path / "chroma",
        embedding=HashEmbeddings(),
        relevance_threshold=0.95,
    )

    hits = knowledge_base.search("请解释快速排序的时间复杂度", top_k=2, method="dense")

    assert hits == []


def test_bm25_tokenization_preserves_repeated_terms():
    assert _bm25_tokens("订单订单 ORD123 ORD123").count("订单") == 2
    assert _bm25_tokens("订单订单 ORD123 ORD123").count("ord123") == 2


def test_bm25_ranks_distinctive_matching_document_first(tmp_path: Path):
    policy = tmp_path / "policy.md"
    policy.write_text(
        "# 政策\n\n## 取消订单\n订单进入仓库拣货后无法直接取消。\n\n"
        "## 发票服务\n订单完成后可以申请电子发票。\n\n"
        "## 账户隐私\n订单查询需要验证用户身份。\n",
        encoding="utf-8",
    )
    kb = PolicyKnowledgeBase(policy_path=policy, persist_directory=tmp_path / "chroma", embedding=HashEmbeddings())
    hits = kb.search("仓库拣货后取消订单", top_k=3, method="lexical")
    assert hits[0]["title"] == "取消订单"
    assert hits[0]["lexical_score"] > 0
    assert kb.search("XYZ789", method="lexical") == []


def test_reranker_reorders_candidates_and_keeps_retrieval_metadata(tmp_path: Path):
    class ReverseReranker:
        def score(self, query, texts):
            assert query == "订单取消"
            return list(range(len(texts)))

    kb = PolicyKnowledgeBase(persist_directory=tmp_path / "chroma", embedding=HashEmbeddings(), reranker=ReverseReranker())
    baseline = kb.search("订单取消", top_k=3, apply_relevance_threshold=False)
    result = kb.search("订单取消", top_k=3, apply_relevance_threshold=False, use_reranker=True, rerank_k=3)
    assert [item["chunk_id"] for item in result] == [item["chunk_id"] for item in reversed(baseline)]
    assert result[0]["rerank_rank"] == 1
    assert "score" in result[0] and "dense_rank" in result[0]
    assert "rerank_score" not in baseline[0]


def test_reranker_does_not_bypass_relevance_filter(tmp_path: Path):
    class UnusedReranker:
        def score(self, query, texts):
            raise AssertionError("不应对过滤后的空候选重排")

    kb = PolicyKnowledgeBase(persist_directory=tmp_path / "chroma", embedding=HashEmbeddings(), relevance_threshold=2.0, reranker=UnusedReranker())
    assert kb.search("xyz987", use_reranker=True) == []
