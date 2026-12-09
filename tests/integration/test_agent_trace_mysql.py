"""需显式启用：验证 MySQL 追踪表的真实写入与状态更新。"""

from uuid import uuid4

import pytest
from dotenv import load_dotenv

from customer_support.mysql_store import _connect
from customer_support.trace_store import create_agent_run, create_route_event, create_tool_event, finish_agent_run


@pytest.mark.integration
def test_trace_mysql_roundtrip():
    load_dotenv()
    run_id = str(uuid4())
    try:
        create_agent_run(run_id=run_id, thread_id="trace-test", agent_id="customer-support")
        create_route_event(run_id=run_id, intent="policy_query", tool_name="search_policy", reason="测试")
        create_tool_event(run_id=run_id, tool_name="search_policy", status="completed", duration_ms=12.34, outcome="partial")
        finish_agent_run(run_id=run_id, status="completed")
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT status, finished_at FROM agent_runs WHERE run_id = %s", (run_id,))
            run = cursor.fetchone()
            cursor.execute("SELECT intent, tool_name FROM agent_run_events WHERE run_id = %s AND event_type = 'route_decision'", (run_id,))
            event = cursor.fetchone()
            cursor.execute("SELECT status, duration_ms, outcome FROM agent_run_events WHERE run_id = %s AND event_type = 'tool_call'", (run_id,))
            tool_event = cursor.fetchone()
        assert run["status"] == "completed"
        assert run["finished_at"] is not None
        assert event == {"intent": "policy_query", "tool_name": "search_policy"}
        assert tool_event["status"] == "completed"
        assert float(tool_event["duration_ms"]) == 12.34
        assert tool_event["outcome"] == "partial"
    finally:
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM agent_run_events WHERE run_id = %s", (run_id,))
            cursor.execute("DELETE FROM agent_runs WHERE run_id = %s", (run_id,))
            connection.commit()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_tool_limit_persists_failed_run(monkeypatch):
    from fastapi import HTTPException
    from langchain_core.language_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage, ToolCall
    from langchain_core.tools import tool
    from langgraph.checkpoint.memory import MemorySaver
    from agents.customer_support_agent import build_customer_support_graph
    from schema import UserInput
    import service.service as service

    class FakeToolModel(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    @tool("probe")
    def probe(value: str) -> str:
        """Read-only test tool."""
        return value

    load_dotenv()
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    thread_id = "trace-limit-" + uuid4().hex
    model = FakeToolModel(responses=[AIMessage(content="", tool_calls=[
        ToolCall(name="probe", id=f"call-{i}", args={"value": str(i)})
    ]) for i in range(6)])
    graph = build_customer_support_graph(model, extra_tools=[probe])
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(service, "get_agent", lambda _: graph)
    try:
        with pytest.raises(HTTPException) as error:
            await service.invoke(UserInput(message="测试", thread_id=thread_id, user_id="test"))
        assert error.value.status_code == 429
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT run_id, status, error_type FROM agent_runs WHERE thread_id = %s", (thread_id,))
            run = cursor.fetchone()
            assert run is not None
            run_id = run["run_id"]
            assert run["status"] == "failed"
            assert run["error_type"] == "ToolCallLimitExceededError"
            cursor.execute("SELECT COUNT(*) AS n FROM agent_run_events WHERE run_id=%s AND event_type='tool_call'", (run_id,))
            assert cursor.fetchone()["n"] == 5
    finally:
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM agent_run_events WHERE run_id IN (SELECT run_id FROM agent_runs WHERE thread_id=%s)", (thread_id,))
            cursor.execute("DELETE FROM agent_runs WHERE thread_id=%s", (thread_id,))
            connection.commit()
