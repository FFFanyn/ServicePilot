"""评估实际检索候选上的证据判断：难负例与 RAG 数据集正例。"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import local

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402
from rag.evidence import DeepSeekEvidenceJudge  # noqa: E402
from rag.retrieval import PolicyKnowledgeBase  # noqa: E402

_thread = local()


def judge_case(item: dict) -> dict:
    if not hasattr(_thread, "judge"):
        _thread.judge = DeepSeekEvidenceJudge()
    started = time.perf_counter()
    try:
        decision = _thread.judge.judge(item["question"], item["candidates"])
        return {
            **item,
            "status": decision.status,
            "supported_chunk_ids": decision.supported_chunk_ids,
            "missing_information": decision.missing_information,
            "error_type": None,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    except Exception as error:
        return {
            **item,
            "status": "unavailable",
            "supported_chunk_ids": [],
            "missing_information": "",
            "error_type": type(error).__name__,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation/rag_cases.json")
    parser.add_argument(
        "--baseline", type=Path, default=ROOT / "evaluation/rag_no_rerank_20261203.json"
    )
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers 必须大于 0")
    load_dotenv(ROOT / ".env")
    import os

    if not os.getenv("DEEPSEEK_API_KEY"):
        parser.error("缺少 DEEPSEEK_API_KEY")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    reports = json.loads(args.baseline.read_text(encoding="utf-8"))
    baseline = next(item for item in reports if item["method"] == "hybrid")
    hard_negatives = {
        item["question"]
        for item in baseline["details"]
        if item["expected"] is None and item["hits"]
    }
    selected = [
        case
        for case in cases
        if case["expected_title"] is not None or case["question"] in hard_negatives
    ]
    kb = PolicyKnowledgeBase()
    kb.ensure_index()
    work = []
    for index, case in enumerate(selected):
        hits = kb.search(case["question"], top_k=2, method="hybrid", use_reranker=False)
        work.append(
            {
                "index": index,
                "question": case["question"],
                "expected_title": case["expected_title"],
                "group": "negative" if case["expected_title"] is None else "positive",
                "candidates": hits,
            }
        )
    results = []
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(judge_case, item) for item in work]
        for future in as_completed(futures):
            results.append(future.result())
            results.sort(key=lambda item: item["index"])
            summary = {
                group: dict(Counter(item["status"] for item in results if item["group"] == group))
                for group in ("positive", "negative")
            }
            report = {
                "completed": len(results),
                "total": len(work),
                "workers": args.workers,
                "baseline": str(args.baseline),
                "top_k": 2,
                "rerank": False,
                "summary": summary,
                "details": results,
            }
            args.report.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"已完成 {len(results)}/{len(work)}", flush=True)


if __name__ == "__main__":
    main()
