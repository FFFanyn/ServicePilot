"""Optional local ONNX cross-encoder for policy retrieval."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Protocol


class Reranker(Protocol):
    """Scores candidates in the same order as the supplied texts."""

    def score(self, query: str, texts: list[str]) -> list[float]: ...


class OnnxPolicyReranker:
    """Lazy-load a pinned, quantized BGE cross-encoder on CPU."""

    model_name = "Xenova/bge-reranker-base"
    revision = "cbd4c47f870c4bb77534e06b8853de9c6e958b82"

    def __init__(self, cache_dir: Path = Path("data/models/reranker"), threads: int = 2):
        self.cache_dir = cache_dir
        self.threads = threads
        self._tokenizer: Any | None = None
        self._session: Any | None = None

    def _load(self) -> None:
        if self._session is not None:
            return
        from huggingface_hub import snapshot_download
        from tokenizers import Tokenizer
        import onnxruntime as ort

        path = Path(
            snapshot_download(
                repo_id=self.model_name,
                revision=self.revision,
                allow_patterns=["tokenizer.json", "onnx/model_quantized.onnx"],
                cache_dir=str(self.cache_dir),
            )
        )
        tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        session = ort.InferenceSession(
            str(path / "onnx/model_quantized.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self._tokenizer = tokenizer
        self._session = session

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        import numpy as np

        self._load()
        encodings = self._tokenizer.encode_batch([(query, text) for text in texts])
        arrays = {
            "input_ids": np.asarray([item.ids for item in encodings], dtype=np.int64),
            "attention_mask": np.asarray(
                [item.attention_mask for item in encodings], dtype=np.int64
            ),
            "token_type_ids": np.asarray([item.type_ids for item in encodings], dtype=np.int64),
        }
        inputs = {item.name: arrays[item.name] for item in self._session.get_inputs()}
        scores = np.asarray(self._session.run(None, inputs)[0]).reshape(-1)
        values = [float(value) for value in scores]
        if len(values) != len(texts) or not all(math.isfinite(value) for value in values):
            raise ValueError("重排模型返回的分数数量或内容无效")
        return values
