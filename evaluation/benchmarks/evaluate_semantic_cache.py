"""评估政策问题对的向量相似度；不连接 Redis 或调用大模型。"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from rag.indexing.embeddings import DEFAULT_MODEL, FastEmbedChineseEmbeddings  # noqa: E402


def cosine(a: list[float], b: list[float]) -> float:
    denominator = math.sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    if denominator == 0:
        raise ValueError("向量长度不能为零")
    return sum(x * y for x, y in zip(a, b, strict=True)) / denominator


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation/semantic_cache_pairs.json")
    parser.add_argument(
        "--report", type=Path, default=ROOT / "evaluation/semantic_cache_report.json"
    )
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if not cases or any(c["label"] not in (0, 1) for c in cases):
        raise ValueError("样例必须非空，label 必须是 0 或 1")
    model = FastEmbedChineseEmbeddings(cache_dir=ROOT / "data/models")
    vectors = {
        question: model.embed_query(question)
        for question in {c[k] for c in cases for k in ("a", "b")}
    }
    results = [
        {**c, "similarity": round(cosine(vectors[c["a"]], vectors[c["b"]]), 6)} for c in cases
    ]
    counts = Counter(c["label"] for c in cases)
    thresholds = []
    for threshold in (0.80, 0.85, 0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 0.99):
        tp = sum(r["label"] == 1 and r["similarity"] >= threshold for r in results)
        fp = sum(r["label"] == 0 and r["similarity"] >= threshold for r in results)
        thresholds.append(
            {
                "threshold": threshold,
                "true_positive": tp,
                "false_positive": fp,
                "positive_recall": round(tp / counts[1], 4) if counts[1] else None,
                "false_positive_rate": round(fp / counts[0], 4) if counts[0] else None,
                "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            }
        )
    report = {
        "model": DEFAULT_MODEL,
        "embedding_mode": "query-query",
        "case_count": len(cases),
        "positive_count": counts[1],
        "negative_count": counts[0],
        "thresholds": thresholds,
        "pairs": results,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps({k: v for k, v in report.items() if k != "pairs"}, ensure_ascii=False, indent=2)
    )
    print(f"结果已保存至 {args.report}")


if __name__ == "__main__":
    main()
