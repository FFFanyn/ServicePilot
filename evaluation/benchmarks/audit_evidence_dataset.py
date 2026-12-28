"""Offline retrieval audit for evidence cases; does not evaluate the model judge."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rag.indexing.documents import load_policy_chunks  # noqa: E402
from rag.retrieval import PolicyKnowledgeBase  # noqa: E402


def main() -> None:
    cases = json.loads((ROOT / "evaluation/evidence_cases.json").read_text(encoding="utf-8"))
    titles = {d.metadata["title"] for d in load_policy_chunks()}
    assert len({case["id"] for case in cases}) == len(cases)
    assert all(set(case["candidate_titles"]).issubset(titles) for case in cases)
    kb = PolicyKnowledgeBase()
    details = []
    for case in cases:
        hits = kb.search(case["question"], top_k=2, method="hybrid")
        retrieved = [hit["title"] for hit in hits]
        details.append(
            {
                "id": case["id"],
                "expected_status": case["expected_status"],
                "reference_titles": case["candidate_titles"],
                "retrieved_titles": retrieved,
                "reference_title_retrieved": bool(set(case["candidate_titles"]) & set(retrieved)),
            }
        )
    positive = [x for x in details if x["expected_status"] in {"sufficient", "partial"}]
    negative = [x for x in details if x["expected_status"] == "insufficient"]
    report = {
        "scope": "offline_retrieval_audit_not_evidence_judge",
        "case_count": len(details),
        "positive_reference_hit_at_2": sum(x["reference_title_retrieved"] for x in positive)
        / len(positive),
        "negative_empty_retrieval": sum(not x["retrieved_titles"] for x in negative)
        / len(negative),
        "details": details,
    }
    path = ROOT / "evaluation/evidence_retrieval_audit.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"样例={len(details)}，充分/部分样例参考标题 Hit@2={report['positive_reference_hit_at_2']:.2%}，不足样例返回空={report['negative_empty_retrieval']:.2%}"
    )
    print(f"报告：{path}；本审计不评测证据判断或最终回答")


if __name__ == "__main__":
    main()
