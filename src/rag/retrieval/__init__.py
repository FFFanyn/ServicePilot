"""Local Chinese RAG pipeline: chunk, embed, persist, retrieve, and fuse."""

from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from rag.indexing.documents import POLICY_PATH, load_policy_chunks
from rag.indexing.embeddings import FastEmbedChineseEmbeddings
from rag.retrieval.lexical import BM25Index, _lexical_overlap
from rag.reranking.rerank import OnnxPolicyReranker, Reranker

DEFAULT_CHROMA_PATH = Path("data/chroma")
COLLECTION_NAME = "customer_service_policy"


class PolicyKnowledgeBase:
    """Persistent Chroma index plus lexical/dense rank fusion."""

    def __init__(
        self,
        policy_path: Path = POLICY_PATH,
        persist_directory: Path = DEFAULT_CHROMA_PATH,
        embedding: Embeddings | None = None,
        relevance_threshold: float = 0.50,
        reranker: Reranker | None = None,
    ) -> None:
        self.policy_path = policy_path
        self.persist_directory = persist_directory
        self.embedding = embedding or FastEmbedChineseEmbeddings()
        self.relevance_threshold = relevance_threshold
        self._reranker = reranker
        self._store: Chroma | None = None
        self._chunks: list[Document] | None = None
        self._bm25_fingerprint: str | None = None
        self._bm25_index: BM25Index | None = None

    @property
    def manifest_path(self) -> Path:
        return self.persist_directory / "manifest.json"

    def _source_fingerprint(self, chunks: list[Document]) -> str:
        payload = {
            "policy": self.policy_path.read_text(encoding="utf-8"),
            "chunks": [document.metadata["chunk_id"] for document in chunks],
            "embedding": type(self.embedding).__name__,
            "model": getattr(self.embedding, "model_name", "injected"),
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _new_store(self) -> Chroma:
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        return Chroma(
            collection_name=COLLECTION_NAME,
            embedding_function=self.embedding,
            persist_directory=str(self.persist_directory),
            collection_metadata={"hnsw:space": "cosine"},
        )

    def ensure_index(self, force_rebuild: bool = False) -> int:
        """Build the vector index only when the source/configuration changed."""
        chunks = load_policy_chunks(self.policy_path)
        fingerprint = self._source_fingerprint(chunks)
        manifest: dict[str, Any] = {}
        if self.manifest_path.exists():
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))

        self._store = self._store or self._new_store()
        indexed_count = len(self._store.get(include=[])["ids"])
        is_current = manifest.get("fingerprint") == fingerprint and indexed_count == len(chunks)
        if force_rebuild or not is_current:
            self._store.delete_collection()
            self._store = self._new_store()
            self._store.add_documents(
                chunks,
                ids=[str(document.metadata["chunk_id"]) for document in chunks],
            )
            self.manifest_path.write_text(
                json.dumps(
                    {
                        "fingerprint": fingerprint,
                        "chunk_count": len(chunks),
                        "model": getattr(self.embedding, "model_name", "injected"),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        self._chunks = chunks
        if self._bm25_fingerprint != fingerprint:
            self._bm25_index = BM25Index(chunks)
            self._bm25_fingerprint = fingerprint
        return len(chunks)

    def _dense_ranking(self, query: str, limit: int) -> list[tuple[Document, float]]:
        if self._store is None:
            raise RuntimeError("ensure_index must run before search")
        return self._store.similarity_search_with_relevance_scores(query, k=limit)

    def _lexical_ranking(self, query: str) -> list[tuple[Document, float]]:
        if self._chunks is None or self._bm25_index is None:
            raise RuntimeError("ensure_index must run before search")
        return self._bm25_index.rank(query)

    def search(
        self,
        query: str,
        top_k: int = 3,
        method: Literal["dense", "lexical", "hybrid"] = "hybrid",
        apply_relevance_threshold: bool = True,
        use_reranker: bool = False,
        rerank_k: int = 8,
    ) -> list[dict[str, Any]]:
        """Retrieve chunks, fuse rankings, and reject insufficiently relevant results."""
        if not query.strip():
            return []
        if top_k < 1 or (use_reranker and rerank_k < top_k):
            raise ValueError("top_k 必须大于 0，且 rerank_k 不能小于 top_k")
        if use_reranker and method != "hybrid":
            raise ValueError("重排仅支持 hybrid 检索")
        self.ensure_index()
        fetch_k = min(max(top_k * 3, 5, rerank_k if use_reranker else 0), len(self._chunks or []))
        dense = self._dense_ranking(query, fetch_k) if method in ("dense", "hybrid") else []
        lexical = self._lexical_ranking(query) if method in ("lexical", "hybrid") else []

        scores: dict[str, float] = {}
        documents: dict[str, Document] = {}
        dense_ranks: dict[str, int] = {}
        dense_relevance: dict[str, float] = {}
        lexical_ranks: dict[str, int] = {}
        lexical_scores: dict[str, float] = {}
        lexical_overlaps: dict[str, float] = {}

        if method in ("dense", "hybrid"):
            for rank, (document, relevance) in enumerate(dense, start=1):
                chunk_id = str(document.metadata["chunk_id"])
                documents[chunk_id] = document
                dense_ranks[chunk_id] = rank
                dense_relevance[chunk_id] = float(relevance)
                scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (10 + rank)

        if method in ("lexical", "hybrid"):
            for rank, (document, lexical_score) in enumerate(lexical, start=1):
                if lexical_score <= 0:
                    continue
                chunk_id = str(document.metadata["chunk_id"])
                documents[chunk_id] = document
                lexical_ranks[chunk_id] = rank
                lexical_scores[chunk_id] = lexical_score
                lexical_overlaps[chunk_id] = _lexical_overlap(query, document)
                # A single accidental bigram (for example "处理") should not
                # override a strong semantic match from the dense retriever.
                lexical_weight = (
                    1.0 if method == "lexical" else min(1.0, lexical_overlaps[chunk_id] * 2)
                )
                scores[chunk_id] = scores.get(chunk_id, 0.0) + lexical_weight / (10 + rank)

        ordered_ids = sorted(scores, key=scores.get, reverse=True)
        if apply_relevance_threshold and method in ("dense", "hybrid"):
            ordered_ids = [
                chunk_id
                for chunk_id in ordered_ids
                if dense_relevance.get(chunk_id, float("-inf")) >= self.relevance_threshold
                or lexical_overlaps.get(chunk_id, 0.0) >= 0.30
            ]
        rerank_scores: dict[str, float] = {}
        rerank_ranks: dict[str, int] = {}
        if use_reranker and ordered_ids:
            candidate_ids = ordered_ids[:rerank_k]
            if self._reranker is None:
                self._reranker = OnnxPolicyReranker()
            candidate_texts = [
                f"{documents[chunk_id].metadata.get('title', '')}\n{documents[chunk_id].page_content}"
                for chunk_id in candidate_ids
            ]
            values = self._reranker.score(query, candidate_texts)
            if len(values) != len(candidate_ids) or not all(
                math.isfinite(value) for value in values
            ):
                raise ValueError("重排模型返回的分数数量或内容无效")
            rerank_scores = dict(zip(candidate_ids, values, strict=True))
            ordered_ids = sorted(
                candidate_ids, key=lambda chunk_id: rerank_scores[chunk_id], reverse=True
            )
            rerank_ranks = {chunk_id: rank for rank, chunk_id in enumerate(ordered_ids, 1)}
        ordered_ids = ordered_ids[:top_k]
        return [
            {
                "title": str(documents[chunk_id].metadata["title"]),
                "content": documents[chunk_id].page_content,
                "source": str(documents[chunk_id].metadata["source"]),
                "chunk_id": chunk_id,
                "score": round(scores[chunk_id], 4),
                **(
                    {"rerank_score": rerank_scores[chunk_id], "rerank_rank": rerank_ranks[chunk_id]}
                    if use_reranker
                    else {}
                ),
                "dense_rank": dense_ranks.get(chunk_id),
                "dense_relevance": (
                    round(dense_relevance[chunk_id], 4) if chunk_id in dense_relevance else None
                ),
                "lexical_rank": lexical_ranks.get(chunk_id),
                "lexical_score": (
                    round(lexical_scores[chunk_id], 4) if chunk_id in lexical_scores else None
                ),
                "lexical_overlap": (
                    round(lexical_overlaps[chunk_id], 4) if chunk_id in lexical_overlaps else None
                ),
            }
            for chunk_id in ordered_ids
        ]


@lru_cache(maxsize=1)
def get_policy_knowledge_base() -> PolicyKnowledgeBase:
    """Reuse one model and Chroma client for all requests in this process."""
    return PolicyKnowledgeBase()
