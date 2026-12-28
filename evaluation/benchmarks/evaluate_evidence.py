"""Evaluate evidence status using curated passages or actual retrieval; no answer generation."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402
from rag.evidence import DeepSeekEvidenceJudge  # noqa: E402
from rag.indexing.documents import load_policy_chunks  # noqa: E402
from rag.retrieval import PolicyKnowledgeBase  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation/evidence_cases.json")
    parser.add_argument("--report", type=Path, default=ROOT / "evaluation/evidence_report.json")
    parser.add_argument("--mode", choices=("curated", "retrieval"), default="curated")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit 必须大于 0")
    load_dotenv(ROOT / ".env")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))[: args.limit]
    if not cases:
        parser.error("评测集不能为空")
    chunks = load_policy_chunks()
    judge = DeepSeekEvidenceJudge()
    kb = PolicyKnowledgeBase() if args.mode == "retrieval" else None
    results = []
    for index, case in enumerate(cases, 1):
        if kb is not None:
            candidates = kb.search(case["question"], top_k=2, method="hybrid")
        else:
            candidates = [
                {
                    "chunk_id": d.metadata["chunk_id"],
                    "title": d.metadata["title"],
                    "source": d.metadata["source"],
                    "content": d.page_content,
                }
                for d in chunks
                if d.metadata["title"] in case["candidate_titles"]
            ]
            if not candidates:
                raise ValueError(f"样例 {case['id']} 的候选标题不存在")
        start = time.perf_counter()
        error = None
        try:
            decision = judge.judge(case["question"], candidates)
            predicted = decision.status
            supported = decision.supported_chunk_ids
        except Exception as exc:
            predicted = "unavailable"
            supported = []
            error = type(exc).__name__
        duration = (time.perf_counter() - start) * 1000
        results.append(
            {
                "id": case["id"],
                "question": case["question"],
                "expected": case["expected_status"],
                "predicted": predicted,
                "candidate_titles": [item["title"] for item in candidates],
                "supported_chunk_ids": supported,
                "duration_ms": round(duration, 2),
                "error_type": error,
            }
        )
        print(f"[{index}/{len(cases)}] {case['id']}: {predicted}", flush=True)
    counts = Counter((item["expected"], item["predicted"]) for item in results)
    usable = [item for item in results if item["predicted"] != "unavailable"]
    report = {
        "mode": args.mode,
        "case_count": len(results),
        "available_count": len(usable),
        "exact_match_including_unavailable": round(
            sum(item["expected"] == item["predicted"] for item in results) / len(results), 4
        ),
        "exact_match_available_only": round(
            sum(item["expected"] == item["predicted"] for item in usable) / len(usable), 4
        )
        if usable
        else None,
        "confusion": [
            {"expected": e, "predicted": p, "count": n} for (e, p), n in sorted(counts.items())
        ],
        "judge_p50_ms": round(median(item["duration_ms"] for item in results), 2),
        "details": results,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"完成：可用 {len(usable)}/{len(results)}，一致率（含不可用）{report['exact_match_including_unavailable']:.2%}，报告 {args.report}"
    )


if __name__ == "__main__":
    main()
