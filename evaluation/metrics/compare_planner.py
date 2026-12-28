"""复核规划器配对试验，单独报告异常对及其复测，不覆盖首跑。"""

import json

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evaluation.metrics.score_multi import DATA, score


def main():
    cases = json.loads((DATA / "multi_100.json").read_text())
    live = json.loads((DATA / "planner_100_live.json").read_text())
    retry = json.loads((DATA / "planner_100_retry.json").read_text())
    assert not live["tickets"] and not retry["tickets"]
    assert live["sha256"] == retry["sha256"]
    ids = set(retry["cases"])
    assert ids <= set(live["cases"]) and len(live["cases"]) == len(cases)
    results = {}
    for label, raw, group in [
        ("all", live, cases),
        ("without_incidents", live, [c for c in cases if str(c["id"]) not in ids]),
        ("retry_only", retry, [c for c in cases if str(c["id"]) in ids]),
    ]:
        grades = score(group, raw)
        for name, metrics in grades.items():
            rows = metrics.pop("rows")
            metrics["zero_calls"] = [x["id"] for x in rows if not x["calls"] and not x["errors"]]
            metrics["failed"] = [x["id"] for x in rows if x["errors"]]
            turns = [t for c in group for t in raw["cases"][str(c["id"])][name]]
            metrics["approval_count"] = sum(bool(t.get("approval")) for t in turns)
            metrics["evidence_only_turns"] = sum(
                bool(t["usage"]) and all(u["stage"] == "evidence" for u in t["usage"])
                for t in turns
            )
        results[label] = grades
        print(label, grades["base"]["total"], grades["new"]["total"])
    (DATA / "planner_100_comparison.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    main()
