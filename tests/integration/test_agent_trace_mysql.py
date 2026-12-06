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
        create_tool_event(run_id=run_id, tool_name="search_policy", status="completed", duration_ms=12.34)
        finish_agent_run(run_id=run_id, status="completed")
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT status, finished_at FROM agent_runs WHERE run_id = %s", (run_id,))
            run = cursor.fetchone()
            cursor.execute("SELECT intent, tool_name FROM agent_run_events WHERE run_id = %s AND event_type = 'route_decision'", (run_id,))
            event = cursor.fetchone()
            cursor.execute("SELECT status, duration_ms FROM agent_run_events WHERE run_id = %s AND event_type = 'tool_call'", (run_id,))
            tool_event = cursor.fetchone()
        assert run["status"] == "completed"
        assert run["finished_at"] is not None
        assert event == {"intent": "policy_query", "tool_name": "search_policy"}
        assert tool_event["status"] == "completed"
        assert float(tool_event["duration_ms"]) == 12.34
    finally:
        with _connect() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM agent_run_events WHERE run_id = %s", (run_id,))
            cursor.execute("DELETE FROM agent_runs WHERE run_id = %s", (run_id,))
            connection.commit()
