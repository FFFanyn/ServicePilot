from unittest.mock import AsyncMock
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolCall
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agents.customer_support_agent import build_customer_support_graph
from schema import StreamInput, UserInput
import service.service as service
import service.streaming as streaming
import customer_support.tools as support_tools


class FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def build_probe(calls):
    @tool("probe")
    def probe(value: str) -> str:
        """Return a test value."""
        calls.append(value)
        return value
    return probe


def tool_response(index):
    return AIMessage(content="", tool_calls=[ToolCall(name="probe", args={"value": str(index)}, id=f"call-{index}")])


@pytest.mark.asyncio
async def test_five_calls_allowed_sixth_blocked():
    calls = []
    graph = build_customer_support_graph(FakeToolModel(responses=[tool_response(i) for i in range(6)]), extra_tools=[build_probe(calls)])
    result = await graph.ainvoke({"messages": [HumanMessage(content="测试")]})
    assert result["messages"][-1].additional_kwargs["tool_call_limit_exceeded"] is True
    assert calls == ["0", "1", "2", "3", "4"]


@pytest.mark.asyncio
async def test_five_calls_then_final_answer():
    calls = []
    model = FakeToolModel(responses=[*[tool_response(i) for i in range(5)], AIMessage(content="完成")])
    graph = build_customer_support_graph(model, extra_tools=[build_probe(calls)])
    result = await graph.ainvoke({"messages": [HumanMessage(content="测试")]}, config={"recursion_limit": 100})
    assert len(calls) == 5
    assert result["messages"][-1].content == "完成"


@pytest.mark.asyncio
async def test_new_request_same_thread_has_new_budget():
    calls = []
    model = FakeToolModel(responses=[*[tool_response(i) for i in range(4)], AIMessage(content="一"), *[tool_response(i) for i in range(4, 8)], AIMessage(content="二")])
    graph = build_customer_support_graph(model, extra_tools=[build_probe(calls)])
    graph.checkpointer = MemorySaver()
    config = {"run_id": uuid4(), "recursion_limit": 100, "configurable": {"thread_id": "test"}}
    await graph.ainvoke({"messages": [HumanMessage(content="第一轮")]}, config=config)
    config["run_id"] = uuid4()
    result = await graph.ainvoke({"messages": [HumanMessage(content="第二轮")]}, config=config)
    assert result["messages"][-1].content == "二"
    assert len(calls) == 8


@pytest.mark.asyncio
async def test_parallel_batch_over_limit_does_not_execute():
    calls = []
    parallel = AIMessage(content="", tool_calls=[ToolCall(name="probe", args={"value": str(i)}, id=f"call-{i}") for i in range(6)])
    graph = build_customer_support_graph(FakeToolModel(responses=[parallel]), extra_tools=[build_probe(calls)])
    result = await graph.ainvoke({"messages": [HumanMessage(content="测试")]}, config={"recursion_limit": 100})
    assert result["messages"][-1].additional_kwargs["tool_call_limit_exceeded"] is True
    assert calls == []


@pytest.mark.asyncio
async def test_next_request_after_limit_has_no_unanswered_tool_calls():
    calls = []
    model = FakeToolModel(responses=[*[tool_response(i) for i in range(6)], AIMessage(content="下一轮")])
    graph = build_customer_support_graph(model, extra_tools=[build_probe(calls)])
    graph.checkpointer = MemorySaver()
    config = {"run_id": uuid4(), "recursion_limit": 100, "configurable": {"thread_id": "failed-test"}}
    await graph.ainvoke({"messages": [HumanMessage(content="第一轮")]}, config=config)
    config["run_id"] = uuid4()
    result = await graph.ainvoke({"messages": [HumanMessage(content="第二轮")]}, config=config)
    messages = result["messages"]
    tool_ids = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    assert all(call["id"] in tool_ids for m in messages if isinstance(m, AIMessage) for call in m.tool_calls)


@pytest.mark.asyncio
async def test_resume_after_human_approval_keeps_tool_working(monkeypatch):
    calls = []
    monkeypatch.setattr(support_tools, "get_order_status", lambda *args: {"ok": True})
    monkeypatch.setattr(support_tools, "create_support_ticket", lambda **kwargs: {"ok": True, "ticket_id": "test"})
    ticket = AIMessage(content="", tool_calls=[ToolCall(name="create_support_ticket", id="ticket", args={
        "order_id": "ORD1001", "phone_last4": "8821", "category": "物流", "summary": "延迟"})])
    model = FakeToolModel(responses=[*[tool_response(i) for i in range(4)], ticket,
                                    *[tool_response(i) for i in range(4, 8)], AIMessage(content="完成")])
    graph = build_customer_support_graph(model, extra_tools=[build_probe(calls)])
    graph.checkpointer = MemorySaver()
    config = {"run_id": uuid4(), "recursion_limit": 100, "configurable": {"thread_id": "test"}}
    state = await graph.ainvoke({"messages": [HumanMessage(content="订单 ORD1001 手机号后四位 8821 创建工单")]}, config=config)
    assert state.get("__interrupt__")
    config["run_id"] = uuid4()
    result = await graph.ainvoke(Command(resume={"decisions": [{"type": "approve"}]}), config=config)
    assert result["messages"][-1].content == "完成"
    assert len(calls) == 8


def limit_error():
    return ToolCallLimitExceededError(thread_count=6, run_count=6, thread_limit=None, run_limit=5)


@pytest.mark.asyncio
async def test_invoke_returns_429_and_marks_trace_failed(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), ainvoke=AsyncMock(side_effect=limit_error()))
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    monkeypatch.setattr(service, "start_run", AsyncMock(return_value="token"))
    finish = AsyncMock()
    monkeypatch.setattr(service, "finish_run", finish)
    with pytest.raises(HTTPException) as error:
        await service.invoke(UserInput(message="测试"))
    assert error.value.status_code == 429
    assert "次数已达上限" in error.value.detail
    assert finish.await_args.kwargs["status"] == "failed"
    assert finish.await_args.kwargs["error_type"] == "ToolCallLimitExceededError"


@pytest.mark.asyncio
async def test_stream_returns_sse_error_and_marks_trace_failed(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    async def events(**kwargs):
        raise limit_error()
        yield
    monkeypatch.setattr(streaming, "get_agent", lambda _: SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), astream=events))
    monkeypatch.setattr(streaming, "start_run", AsyncMock(return_value="token"))
    finish = AsyncMock()
    monkeypatch.setattr(streaming, "finish_run", finish)
    chunks = [chunk async for chunk in streaming.message_generator(StreamInput(message="测试"))]
    assert '"type": "error"' in chunks[0]
    assert "次数已达上限" in chunks[0]
    assert chunks[-1] == "data: [DONE]\n\n"
    assert finish.await_args.kwargs["status"] == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("stream_mode", [False, True])
async def test_real_graph_surfaces_limit_through_service(monkeypatch, stream_mode):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "false")
    calls = []
    graph = build_customer_support_graph(
        FakeToolModel(responses=[tool_response(i) for i in range(6)]),
        extra_tools=[build_probe(calls)],
    )
    graph.checkpointer = MemorySaver()
    if stream_mode:
        monkeypatch.setattr(streaming, "get_agent", lambda _: graph)
        chunks = [chunk async for chunk in streaming.message_generator(
            StreamInput(message="测试", thread_id="stream-limit", user_id="u")
        )]
        assert any('"type": "error"' in chunk and "次数已达上限" in chunk for chunk in chunks)
        assert chunks[-1] == "data: [DONE]\n\n"
    else:
        monkeypatch.setattr(service, "get_agent", lambda _: graph)
        with pytest.raises(HTTPException) as error:
            await service.invoke(UserInput(message="测试", thread_id="invoke-limit", user_id="u"))
        assert error.value.status_code == 429
    assert len(calls) == 5
