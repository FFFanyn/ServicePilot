import subprocess
import sys

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver

from agents.conversation_context import compact
from agents.customer_support_agent import build_customer_support_graph
from customer_support import conversation_memory as memory
from schema import UserInput
from service.agent_input import _handle_input


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "profile.db")


def test_profile_lifetime():
    save = memory.update_memory
    assert "简洁" in save("a", "以后回答简洁一点", now=0)
    assert "详细" in save("a", "以后回答详细一点", now=1)
    assert "耳机、左耳无声、退款" in save("a", "耳机左耳没有声音，退款 ORD1001 手机尾号8821", now=2)
    assert "退款" in save("a", "继续", now=3)
    assert b"8821" not in memory.DB_PATH.read_bytes()
    assert save("b", "继续", now=4) == ""
    assert save("a", "继续", now=604802) == "回答偏好为详细。"
    save("a", "清除长期记忆")
    assert save("a", "继续") == ""


def test_private_scope():
    private, owner = memory.resolve_scope("t", "a"*64)
    assert memory.resolve_scope("t2", "a"*64)[1] == owner
    assert memory.resolve_scope("t", "b"*64)[0] != private
    assert memory.resolve_scope("t", None) == ("t", None)
    with pytest.raises(ValueError):
        memory.resolve_scope(private, None)
    with pytest.raises(ValueError):
        memory.resolve_scope("t", "weak")


def test_restart():
    memory.update_memory("a", "以后回答详细一点")
    code = """
import sys
from pathlib import Path
from customer_support import conversation_memory as memory
memory.DB_PATH = Path(sys.argv[1])
assert "详细" in memory.update_memory("a", "继续")
"""
    subprocess.run([sys.executable, "-c", code, str(memory.DB_PATH)],
                   cwd=memory.Path(memory.__file__).parents[1], check=True)


def test_compact_preserves_tool_pair():
    old = [HumanMessage("订单 ORD1001"), AIMessage("历史" * 500)]
    active = [HumanMessage("查物流"), AIMessage(content="", tool_calls=[
        {"name": "get_logistics_status", "args": {}, "id": "x"}
    ]), ToolMessage(content="结果", tool_call_id="x")]
    items = old + active
    kept, summary = compact(items, budget=10)
    assert kept == active and "订单" in summary and "1001" not in summary
    assert len(items) == 5
    assert len(compact([HumanMessage("你好") for _ in range(12)])[0]) == 8


class RecordingModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.asyncio
async def test_cross_thread_model_context(monkeypatch):
    seen = []
    original = FakeMessagesListChatModel._generate

    def record(self, messages, *args, **kwargs):
        seen.append(messages)
        return original(self, messages, *args, **kwargs)

    monkeypatch.setattr(RecordingModel, "_generate", record)
    for thread, key, message in [
        ("one", "a", "以后回答简洁一点"), ("two", "a", "你好"), ("two", "b", "你好")
    ]:
        graph = build_customer_support_graph(RecordingModel(responses=[AIMessage("好")]))
        graph.checkpointer = MemorySaver()
        data = UserInput(message=message, thread_id=thread, user_id="same",
                         agent_config={"memory_key": key * 64})
        kwargs, _ = await _handle_input(data, graph, "customer-support")
        assert key * 64 not in str(kwargs)
        if thread == "one":
            await graph.ainvoke(**kwargs)
        else:
            async for _ in graph.astream(**kwargs):
                pass
    assert "回答偏好为简洁" in seen[1][0].content
    assert "回答偏好为简洁" not in seen[2][0].content
