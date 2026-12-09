import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolCall, ToolMessage
from langchain_core.language_models import FakeMessagesListChatModel
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agents.customer_support_agent import build_customer_support_graph
from agents.tool_trace_middleware import tool_trace_middleware
from customer_support import trace_service, trace_store
import customer_support.tools as support_tools


class FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "message_status", "expected_status", "expected_outcome"),
    [
        ('{"ok": false, "error_code": "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"}', "success", "completed", "business_error"),
        ('{"ok": true}', "success", "completed", "success"),
        ('{"evidence_status": "unavailable"}', "success", "completed", "unavailable"),
        ('{"evidence_status": "sufficient"}', "success", "completed", "success"),
        ('{"evidence_status": "partial"}', "success", "completed", "partial"),
        ('{"evidence_status": "insufficient"}', "success", "completed", "insufficient_evidence"),
        ("普通文本", "success", "completed", "unknown"),
        ('{"ok": true}', "error", "error", "unknown"),
    ],
)
async def test_tool_outcome_logged_without_exposing_content(
    monkeypatch, caplog, content, message_status, expected_status, expected_outcome
):
    recorded = AsyncMock()
    monkeypatch.setattr("agents.tool_trace_middleware.record_tool_call", recorded)
    request = SimpleNamespace(tool_call={"name": "get_order_status", "id": "call-1", "args": {}})
    result = ToolMessage(content=content, tool_call_id="call-1", status=message_status)

    async def handler(_request):
        return result

    with caplog.at_level("INFO", logger="agents.tool_trace_middleware"):
        actual = await tool_trace_middleware.awrap_tool_call(request, handler)

    assert actual is result
    assert f"status={expected_status}" in caplog.text
    assert f"outcome={expected_outcome}" in caplog.text
    assert content not in caplog.text
    assert recorded.await_args.kwargs["status"] == expected_status
    assert recorded.await_args.kwargs["outcome"] == expected_outcome


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["completed", "tool_error", "exception", "cancelled"])
async def test_tool_middleware_preserves_result_and_records_status(monkeypatch, outcome):
    recorded = AsyncMock()
    monkeypatch.setattr("agents.tool_trace_middleware.record_tool_call", recorded)
    request = SimpleNamespace(tool_call={"name": "get_order_status", "id": "call-1", "args": {"phone": "secret"}})
    result = ToolMessage(content="result", tool_call_id="call-1", status="error" if outcome == "tool_error" else "success")

    async def handler(_request):
        if outcome == "exception":
            raise ValueError("private")
        if outcome == "cancelled":
            raise asyncio.CancelledError()
        return result

    if outcome == "exception":
        with pytest.raises(ValueError):
            await tool_trace_middleware.awrap_tool_call(request, handler)
    elif outcome == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await tool_trace_middleware.awrap_tool_call(request, handler)
    else:
        assert await tool_trace_middleware.awrap_tool_call(request, handler) is result

    data = recorded.await_args.kwargs
    assert data["tool_name"] == "get_order_status"
    assert data["status"] == ("error" if outcome in {"tool_error", "exception"} else outcome)
    assert data["duration_ms"] >= 0
    assert "secret" not in str(data)
    assert data.get("error_type") == ("ValueError" if outcome == "exception" else None)
    if outcome == "exception":
        assert data["outcome"] == "internal_error"


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approve", "reject"])
async def test_hitl_does_not_record_execution_before_approval(monkeypatch, decision):
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    writes = []
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: None)
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: None)
    monkeypatch.setattr(trace_store, "create_route_event", lambda **kw: None)
    monkeypatch.setattr(trace_store, "create_tool_event", lambda **kw: writes.append(kw))
    monkeypatch.setattr(support_tools, "get_order_status", lambda *args: {"ok": True})
    create_ticket = lambda **kwargs: {"ok": True, "ticket_id": "fake-ticket"}
    monkeypatch.setattr(support_tools, "create_support_ticket", create_ticket)
    arguments = {"order_id": "ORD1001", "phone_last4": "8821", "category": "物流", "summary": "延迟"}
    model = FakeToolModel(responses=[
        AIMessage(content="", tool_calls=[ToolCall(name="create_support_ticket", args=arguments, id="call-1")]),
        AIMessage(content="已处理"),
    ])
    graph = build_customer_support_graph(model)
    graph.checkpointer = MemorySaver()
    config = {"configurable": {"thread_id": "t"}}

    token = await trace_service.start_run(run_id="first-run", thread_id="t", agent_id="customer-support")
    interrupted = await graph.ainvoke({"messages": [HumanMessage(content="为订单 ORD1001 创建工单，手机号后四位 8821")]}, config=config)
    await trace_service.finish_run(token, run_id="first-run", status="interrupted")
    assert interrupted.get("__interrupt__")
    assert writes == []

    token = await trace_service.start_run(run_id="second-run", thread_id="t", agent_id="customer-support")
    await graph.ainvoke(Command(resume={"decisions": [{"type": decision}]}), config=config)
    await trace_service.finish_run(token, run_id="second-run", status="completed")
    if decision == "approve":
        assert len(writes) == 1
        assert writes[0]["run_id"] == "second-run"
        assert writes[0]["tool_name"] == "create_support_ticket"
        assert writes[0]["status"] == "completed"
    else:
        assert writes == []


@pytest.mark.asyncio
async def test_event_write_failure_does_not_block_tool(monkeypatch):
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: None)
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: None)
    def fail(**kwargs):
        raise OSError("unavailable")
    monkeypatch.setattr(trace_store, "create_tool_event", fail)
    token = await trace_service.start_run(run_id="run", thread_id="t", agent_id="agent")
    result = ToolMessage(content="ok", tool_call_id="call-1")
    async def handler(request):
        return result
    actual = await tool_trace_middleware.awrap_tool_call(
        SimpleNamespace(tool_call={"name": "search_policy"}), handler
    )
    await trace_service.finish_run(token, run_id="run", status="completed")
    assert actual is result


@pytest.mark.asyncio
async def test_tool_timeout_records_classification_without_exception_message(monkeypatch):
    recorded = AsyncMock()
    monkeypatch.setattr("agents.tool_trace_middleware.record_tool_call", recorded)
    async def handler(request):
        raise TimeoutError("sensitive detail")
    with pytest.raises(TimeoutError):
        await tool_trace_middleware.awrap_tool_call(
            SimpleNamespace(tool_call={"name": "get_logistics_status"}), handler
        )
    assert recorded.await_args.kwargs["outcome"] == "timeout"
    assert recorded.await_args.kwargs["error_type"] == "TimeoutError"
    assert "sensitive detail" not in str(recorded.await_args.kwargs)
