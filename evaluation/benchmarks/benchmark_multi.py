"""在固定演示库中交替测量两个版本的客服图。"""

import argparse
import asyncio
import contextvars
import hashlib
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation"
sys.path[:0] = [str(ROOT / "src"), str(DATA / "baselines")]
usage = contextvars.ContextVar("usage", default=None)


def meter(response, stage, start):
    log = usage.get()
    if log is None:
        return
    data = response.usage_metadata or {}
    log.append(
        dict(
            stage=stage,
            seconds=round(time.perf_counter() - start, 4),
            input=data.get("input_tokens"),
            output=data.get("output_tokens"),
        )
    )


async def main(db, args):
    os.chdir(ROOT)
    load_dotenv(ROOT / ".env")
    os.environ.update(
        BUSINESS_DATABASE_TYPE="sqlite",
        CUSTOMER_SUPPORT_DB_PATH=str(db),
        RAG_EVIDENCE_CHECK_ENABLED="true",
        RAG_RERANK_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    import importlib

    from langchain_core.messages import HumanMessage, ToolMessage
    from langchain_deepseek import ChatDeepSeek
    from langgraph.checkpoint.memory import MemorySaver

    from agents import customer_agent as service
    from infrastructure.repositories.orders import initialize_database
    from orchestration.task_schema import payload
    from rag.retrieval import get_policy_knowledge_base

    baseline = importlib.import_module(args.baseline)
    initialize_database(db)
    get_policy_knowledge_base().search(
        "电子产品保修期限", top_k=2, method="hybrid", use_reranker=False
    )
    model = service._build_deepseek_model()
    model.stream_usage = True
    graphs = {"new": service.build_customer_support_graph(model)}
    with (
        patch.object(service, "multi_intent", baseline.multi_intent),
        patch.object(service, "isolate_read_failure", baseline.isolate_read_failure),
    ):
        graphs["base"] = service.build_customer_support_graph(model)
    for graph in graphs.values():
        graph.checkpointer = MemorySaver()
    original_sync = ChatDeepSeek.invoke
    original_async = ChatDeepSeek.ainvoke

    def sync(self, *a, **kw):
        start = time.perf_counter()
        result = original_sync(self, *a, **kw)
        meter(result, "evidence", start)
        return result

    async def async_call(self, *a, **kw):
        start = time.perf_counter()
        result = await original_async(self, *a, **kw)
        stage = kw.get("tool_choice", {})
        name = (
            stage.get("function", {}).get("name", "agent") if isinstance(stage, dict) else "agent"
        )
        meter(result, name, start)
        return result

    cases = json.loads((DATA / "multi_100.json").read_text())
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]
    random.Random(2026).shuffle(cases)
    path = DATA / args.out
    inputs = [
        "evaluation/multi_100.json",
        f"evaluation/baselines/{args.baseline}.py",
        "src/orchestration/planner.py",
        "src/orchestration/controller.py",
        "src/orchestration/fast_answers.py",
    ]
    report = {
        "model": model.model_name,
        "concurrency": args.workers,
        "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in inputs},
        "cases": {},
    }
    if path.exists():
        raise FileExistsError(path)
    gate = asyncio.Semaphore(args.workers)

    async def evaluate(case, version):
        key = version + str(case["id"])
        config = {"configurable": {"thread_id": key, "require_ticket_approval": True}}
        row = []
        offset = 0
        for text in case["turns"]:
            log = []
            token = usage.set(log)
            turn = {"usage": log}
            row.append(turn)
            try:
                start = time.perf_counter()
                async with asyncio.timeout(120):
                    result = await graphs[version].ainvoke(
                        {"messages": [HumanMessage(content=text)]}, config
                    )
                turn["seconds"] = round(time.perf_counter() - start, 4)
                msgs = result["messages"][offset:]
                offset += len(msgs)
                calls = {call["id"]: call for m in msgs for call in getattr(m, "tool_calls", [])}
                turn["tools"] = []
                for m in msgs:
                    if isinstance(m, ToolMessage):
                        data = payload(m)
                        turn["tools"].append(
                            {
                                "tool": m.name,
                                "status": m.status,
                                "args": calls.get(m.tool_call_id, {}).get("args", {}),
                                "sources": [ref.get("title") for ref in data.get("references", [])],
                                **{
                                    k: data[k]
                                    for k in ("ok", "eligible", "title", "evidence_status")
                                    if k in data
                                },
                            }
                        )
                interrupted = bool(result.get("__interrupt__"))
                turn["approval"] = (
                    [
                        c["args"].get("order_id")
                        for c in calls.values()
                        if c["name"] == "create_support_ticket"
                    ]
                    if interrupted
                    else []
                )
                turn["answer"] = "" if interrupted else msgs[-1].text
                turn["pending"] = bool(msgs[-1].additional_kwargs.get("pending_tasks"))
                if interrupted:
                    break
            except Exception as exc:
                turn["error"] = type(exc).__name__
                turn["seconds"] = round(time.perf_counter() - start, 4)
                break
            finally:
                usage.reset(token)
        return row

    async def pair(i, case):
        async with gate:
            versions = ["base", "new"] if i % 2 == 0 else ["new", "base"]
            row = {v: await evaluate(case, v) for v in versions}
            report["cases"][case["id"]] = row
            with sqlite3.connect(db) as con:
                report["tickets"] = con.execute("select count(*) from support_tickets").fetchone()[
                    0
                ]
            temp = path.with_suffix(".part")
            temp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            temp.replace(path)
            if len(report["cases"]) % 10 == 0 or len(cases) < 10:
                print(len(report["cases"]), case["id"], flush=True)

    with (
        patch.object(ChatDeepSeek, "invoke", sync),
        patch.object(ChatDeepSeek, "ainvoke", async_call),
    ):
        await asyncio.gather(*(pair(i, c) for i, c in enumerate(cases)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--baseline", choices=["multi_v1", "multi_v2"], default="multi_v2")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--ids", type=int, nargs="+")
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(main(Path(tmp) / "demo.db", parser.parse_args()))
