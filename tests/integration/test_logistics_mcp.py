"""本机真实 stdio MCP 服务；业务数据放在临时 SQLite。"""

import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolCall
from langgraph.checkpoint.memory import MemorySaver
from dotenv import load_dotenv

from agents.customer_support_agent import build_customer_support_graph
from customer_support import trace_store
from customer_support.mcp_logistics import load_logistics_tools
from schema import UserInput
import service.service as service


class FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.integration
@pytest.mark.asyncio
async def test_stdio_logistics_tool_and_agent_trace(monkeypatch, tmp_path):
    monkeypatch.setenv("BUSINESS_DATABASE_TYPE", "sqlite")
    monkeypatch.setenv("CUSTOMER_SUPPORT_DB_PATH", str(tmp_path / "mcp.db"))
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    writes = []
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: writes.append(("start", kw)))
    monkeypatch.setattr(trace_store, "create_route_event", lambda **kw: writes.append(("route", kw)))
    monkeypatch.setattr(trace_store, "create_tool_event", lambda **kw: writes.append(("tool", kw)))
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: writes.append(("finish", kw)))

    tools = await load_logistics_tools()
    assert [tool.name for tool in tools] == ["get_logistics_status"]
    call = {"type": "tool_call", "name": "get_logistics_status", "id": "call-direct",
            "args": {"order_id": "ORD1001", "phone_last4": "0000"}}
    invalid = await tools[0].ainvoke(call)
    body = json.loads(invalid.content[0]["text"])
    assert body["ok"] is False
    assert body["error_code"] == "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"

    model = FakeToolModel(responses=[
        AIMessage(content="", tool_calls=[ToolCall(name="get_logistics_status", id="call-1",
                  args={"order_id": "ORD1001", "phone_last4": "8821"})]),
        AIMessage(content="订单正在运输中。"),
    ])
    graph = build_customer_support_graph(model, extra_tools=tools)
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(service, "get_agent", lambda _: graph)
    result = await service.invoke(UserInput(message="订单 ORD1001 的物流状态，手机号后四位 8821", thread_id="mcp-test", user_id="u"))
    assert result.content == "订单正在运输中。"
    routes = [data for kind, data in writes if kind == "route"]
    events = [data for kind, data in writes if kind == "tool"]
    assert routes[0]["tool_name"] == "get_logistics_status"
    assert len(events) == 1
    assert events[0]["tool_name"] == "get_logistics_status"
    assert events[0]["run_id"] == result.run_id
    assert events[0]["status"] == "completed"
    assert events[0]["outcome"] == "success"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_stdio_logistics_with_local_mysql(monkeypatch):
    load_dotenv()
    monkeypatch.setenv("BUSINESS_DATABASE_TYPE", "mysql")
    tools = await load_logistics_tools()
    async def query(order_id, phone):
        message = await tools[0].ainvoke({"type": "tool_call", "name": "get_logistics_status", "id": "mysql-read",
                                         "args": {"order_id": order_id, "phone_last4": phone}})
        return json.loads(message.content[0]["text"])
    valid = await query("ORD1001", "8821")
    wrong_phone = await query("ORD1001", "0000")
    missing_order = await query("ORD9999", "0000")
    assert valid["ok"] is True
    assert valid["status"] == "运输中"
    assert wrong_phone == missing_order
    assert wrong_phone["error_code"] == "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"
