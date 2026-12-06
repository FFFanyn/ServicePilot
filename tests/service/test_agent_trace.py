import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.language_models import FakeMessagesListChatModel
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Interrupt

from customer_support import trace_service, trace_store
from customer_support.question_router import QuestionRouter
from schema import StreamInput, UserInput
import service.service as service
import service.streaming as streaming
from agents.customer_support_agent import build_customer_support_graph


class FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.fixture
def trace_writes(monkeypatch):
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    writes = []
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: writes.append(("start", kw)))
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: writes.append(("finish", kw)))
    monkeypatch.setattr(trace_store, "create_route_event", lambda **kw: writes.append(("route", kw)))
    return writes


@pytest.mark.asyncio
async def test_invoke_records_route_and_run_with_same_id(monkeypatch, trace_writes):
    async def invoke(**kwargs):
        await trace_service.record_route(QuestionRouter().route("退款政策"))
        return [("values", {"messages": [AIMessage(content="结果")]})]

    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), ainvoke=invoke)
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    result = await service.invoke(UserInput(message="退款政策", thread_id="t", user_id="u"))
    assert [kind for kind, _ in trace_writes] == ["start", "route", "finish"]
    assert all(row["run_id"] == result.run_id for _, row in trace_writes)
    assert trace_writes[1][1]["intent"] == "policy_query"
    assert trace_writes[-1][1]["status"] == "completed"


@pytest.mark.asyncio
async def test_stream_interrupt_is_recorded(monkeypatch, trace_writes):
    async def events(**kwargs):
        yield ("updates", {"__interrupt__": [Interrupt(value="确认？", id="i")]})

    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), astream=events)
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    chunks = [chunk async for chunk in streaming.message_generator(StreamInput(message="你好"), agent_id="other")]
    assert chunks[-1] == "data: [DONE]\n\n"
    assert trace_writes[-1][1]["status"] == "interrupted"


@pytest.mark.asyncio
async def test_stream_cancel_is_not_success(monkeypatch, trace_writes):
    async def events(**kwargs):
        raise asyncio.CancelledError()
        yield  # pragma: no cover

    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), astream=events)
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    with pytest.raises(asyncio.CancelledError):
        _ = [chunk async for chunk in streaming.message_generator(StreamInput(message="你好"))]
    assert trace_writes[-1][1]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_trace_database_failure_does_not_block_invoke(monkeypatch):
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    def fail(**kwargs):
        raise OSError("database unavailable")
    monkeypatch.setattr(trace_store, "create_agent_run", fail)
    agent = SimpleNamespace(
        aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])),
        ainvoke=AsyncMock(return_value=[("values", {"messages": [AIMessage(content="结果")]})]),
    )
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    assert (await service.invoke(UserInput(message="你好"))).content == "结果"


@pytest.mark.asyncio
async def test_context_does_not_cross_concurrent_runs(monkeypatch, trace_writes):
    async def execute(run_id):
        token = await trace_service.start_run(run_id=run_id, thread_id="t", agent_id="customer-support")
        await asyncio.sleep(0)
        await trace_service.record_route(QuestionRouter().route("退款政策"))
        await trace_service.finish_run(token, run_id=run_id, status="completed")

    await asyncio.gather(execute("run-a"), execute("run-b"))
    assert {data["run_id"] for kind, data in trace_writes if kind == "route"} == {"run-a", "run-b"}


@pytest.mark.asyncio
async def test_actual_graph_middleware_receives_run_context(monkeypatch, trace_writes):
    graph = build_customer_support_graph(FakeToolModel(responses=[AIMessage(content="你好")]))
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(service, "get_agent", lambda _: graph)
    response = await service.invoke(UserInput(message="你好", thread_id="t", user_id="u"))
    routes = [data for kind, data in trace_writes if kind == "route"]
    assert len(routes) == 1
    assert routes[0]["run_id"] == response.run_id
    assert routes[0]["intent"] == "fallback"


@pytest.mark.asyncio
async def test_actual_stream_graph_middleware_receives_run_context(monkeypatch, trace_writes):
    graph = build_customer_support_graph(FakeToolModel(responses=[AIMessage(content="你好")]))
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(streaming, "get_agent", lambda _: graph)
    chunks = [chunk async for chunk in streaming.message_generator(
        StreamInput(message="你好", thread_id="t", user_id="u"), agent_id="customer-support"
    )]
    assert chunks[-1] == "data: [DONE]\n\n"
    assert trace_writes[-1][1]["status"] == "completed"
    route = next(data for kind, data in trace_writes if kind == "route")
    assert route["run_id"] == trace_writes[0][1]["run_id"]
