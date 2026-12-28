"""真实 DeepSeek 客服评测。只使用临时演示库，遇到审批立即停止。"""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")
os.environ.update(
    BUSINESS_DATABASE_TYPE="sqlite",
    RAG_EVIDENCE_CHECK_ENABLED="true",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
)


async def main(db):
    os.environ["CUSTOMER_SUPPORT_DB_PATH"] = str(db)
    from langchain_core.messages import HumanMessage, ToolMessage
    from langgraph.checkpoint.memory import MemorySaver

    from agents.customer_agent import _build_deepseek_model, build_customer_support_graph
    from infrastructure.repositories.orders import initialize_database

    initialize_database(db)
    model = _build_deepseek_model()
    if "--diagnose" in sys.argv:
        from orchestration.controller import PLANNER, Plan, structured

        replay = json.loads(Path(sys.argv[-1]).read_text())["cases"]["8"]["turns"]
        context = {
            "当前请求": replay[1]["input"],
            "待补充": replay[0]["plan"][:1],
            "近期用户输入": [replay[0]["input"]],
        }
        plan = await structured(model, Plan, PLANNER, json.dumps(context, ensure_ascii=False))
        print(plan.model_dump_json())
        return
    graph = build_customer_support_graph(model)
    graph.checkpointer = MemorySaver()
    import sqlite3

    from orchestration.task_schema import payload

    cases = json.loads((ROOT / "evaluation/multi_live_cases.json").read_text())
    path = ROOT / "evaluation" / time.strftime("multi_live_%Y%m%d_%H%M%S.json")
    print(path, flush=True)
    report = {"model": model.model_name, "database": "sqlite", "mcp": False, "cases": {}}
    limit = asyncio.Semaphore(2)

    async def run(i, spec):
        name, prompts, intents, tools, *approval = spec
        config = {"configurable": {"thread_id": str(i), "require_ticket_approval": True}}
        row = {"name": name, "turns": []}
        offset = 0
        async with limit:
            try:
                for text in prompts if isinstance(prompts, list) else [prompts]:
                    start = time.perf_counter()
                    async with asyncio.timeout(120):
                        result = await graph.ainvoke(
                            {"messages": [HumanMessage(content=text)]}, config
                        )
                    msgs = result["messages"][offset:]
                    offset += len(msgs)
                    plan = next(
                        (
                            m.additional_kwargs["support_task_plan"]["tasks"]
                            for m in msgs
                            if "support_task_plan" in m.additional_kwargs
                        ),
                        [],
                    )
                    records = []
                    for m in msgs:
                        if isinstance(m, ToolMessage):
                            data = payload(m)
                            records.append(
                                {
                                    "name": m.name,
                                    "status": m.status,
                                    **{
                                        k: data[k]
                                        for k in (
                                            "ok",
                                            "eligible",
                                            "order_id",
                                            "title",
                                            "evidence_status",
                                            "error_code",
                                        )
                                        if k in data
                                    },
                                }
                            )
                    interrupted = bool(result.get("__interrupt__"))
                    row["turns"].append(
                        {
                            "input": text,
                            "seconds": round(time.perf_counter() - start, 3),
                            "plan": plan,
                            "tools": records,
                            "interrupt": interrupted,
                            "batches": [
                                m.tool_calls for m in msgs if getattr(m, "tool_calls", None)
                            ],
                            "answer": msgs[-1].text if not interrupted else "",
                        }
                    )
                    if interrupted:
                        break
                row["intent_match"] = sorted(
                    t["intent"] for t in row["turns"][0]["plan"]
                ) == sorted(intents.split())
                row["tools_match"] = sorted(
                    t["name"] for turn in row["turns"] for t in turn["tools"]
                ) == sorted(tools.split())
                row["approval_match"] = interrupted == bool(approval)
            except Exception as exc:
                row["error"] = type(exc).__name__
            report["cases"][str(i)] = row
            with sqlite3.connect(db) as con:
                report["tickets"] = con.execute("select count(*) from support_tickets").fetchone()[
                    0
                ]
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print(
                i,
                name,
                row.get("error"),
                row.get("intent_match"),
                row.get("tools_match"),
                row.get("approval_match"),
                flush=True,
            )

    await asyncio.gather(*(run(i, spec) for i, spec in enumerate(cases, 1)))
    if "--benchmark" in sys.argv:
        from tools import search_policy_tool

        async def lookup(query):
            return await search_policy_tool.ainvoke({"query": query})

        report["benchmark"] = []
        queries = ["电子产品保修多久？", "发票最晚多少天能申请？"]
        for i in range(4):
            for mode in ["serial", "parallel"] if i % 2 == 0 else ["parallel", "serial"]:
                start = time.perf_counter()
                if mode == "serial":
                    values = [await lookup(q) for q in queries]
                else:
                    values = await asyncio.gather(*(lookup(q) for q in queries))
                report["benchmark"].append(
                    {
                        "pair": i + 1,
                        "mode": mode,
                        "queries": queries,
                        "seconds": round(time.perf_counter() - start, 3),
                        "evidence": [v.get("evidence_status") for v in values],
                        "titles": [v.get("title") for v in values],
                    }
                )
                path.write_text(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(main(Path(tmp) / "demo.db"))
