"""Local Chinese embedding model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.embeddings import Embeddings

DEFAULT_MODEL = "BAAI/bge-small-zh-v1.5"


class FastEmbedChineseEmbeddings(Embeddings):
    """Small ONNX-based Chinese embeddings with lazy model loading."""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        cache_dir: Path = Path("data/models"),
        threads: int = 2,
    ) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.threads = threads
        self._model: Any | None = None

    def _load_model(self) -> Any:
        if self._model is None:
            from fastembed import TextEmbedding

            self.cache_dir.mkdir(parents=True, exist_ok=True)
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(self.cache_dir),
                threads=self.threads,
                lazy_load=True,
            )
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed knowledge-base chunks as passages."""
        vectors = self._load_model().passage_embed(texts, batch_size=32)
        return [vector.tolist() for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        """Embed one user question using the model's query mode."""
        vector = next(iter(self._load_model().query_embed([text])))
        return vector.tolist()
