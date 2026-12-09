"""本机真实 stdio MCP 服务；业务数据放在临时 SQLite。"""

import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolCall
from langgraph.checkpoint.memory import MemorySaver
from dotenv import load_dotenv

from agents.customer_support_agent import build_customer_support_graph
from customer_support import trace_service, trace_store
from customer_support.mcp_orders import EXPECTED_TOOLS, load_order_tools
from customer_support.tools import CUSTOMER_SUPPORT_TOOLS
from schema import UserInput
import service.service as service


class FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "question"), [
    ("get_order_status", "查询订单 ORD1002 的状态，手机号后四位 8821"),
    ("get_logistics_status", "查询订单 ORD1002 的物流状态，手机号后四位 8821"),
    ("check_refund_eligibility", "订单 ORD1002 能退款吗，手机号后四位 8821"),
])
async def test_stdio_logistics_tool_and_agent_trace(monkeypatch, tmp_path, name, question):
    monkeypatch.setenv("BUSINESS_DATABASE_TYPE", "sqlite")
    monkeypatch.setenv("CUSTOMER_SUPPORT_DB_PATH", str(tmp_path / "mcp.db"))
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    writes = []
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: writes.append(("start", kw)))
    monkeypatch.setattr(trace_store, "create_route_event", lambda **kw: writes.append(("route", kw)))
    monkeypatch.setattr(trace_store, "create_tool_event", lambda **kw: writes.append(("tool", kw)))
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: writes.append(("finish", kw)))

    tools = await load_order_tools()
    assert {tool.name for tool in tools} == EXPECTED_TOOLS
    by_name = {tool.name: tool for tool in tools}
    call = {"type": "tool_call", "name": "get_logistics_status", "id": "call-direct",
            "args": {"order_id": "ORD1001", "phone_last4": "0000"}}
    invalid = await by_name["get_logistics_status"].ainvoke(call)
    body = json.loads(invalid.content[0]["text"])
    assert body["ok"] is False
    assert body["error_code"] == "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"
    for tool_name in ("get_order_status", "get_logistics_status", "check_refund_eligibility"):
        response = await by_name[tool_name].ainvoke({"type": "tool_call", "name": tool_name, "id": tool_name,
                                               "args": {"order_id": "ORD1002", "phone_last4": "8821"}})
        data = json.loads(response.content[0]["text"])
        assert data["ok"] is True
        if tool_name == "check_refund_eligibility":
            assert data["eligible"] is True

    model = FakeToolModel(responses=[
        AIMessage(content="", tool_calls=[ToolCall(name=name, id="call-1",
                  args={"order_id": "ORD1002", "phone_last4": "8821"})]),
        AIMessage(content="已处理。"),
    ])
    local_tools = [tool for tool in CUSTOMER_SUPPORT_TOOLS if tool.name not in EXPECTED_TOOLS]
    graph = build_customer_support_graph(model, tools=[*local_tools, *tools])
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(service, "get_agent", lambda _: graph)
    result = await service.invoke(UserInput(message=question, thread_id="mcp-test", user_id="u"))
    assert result.content == "已处理。"
    routes = [data for kind, data in writes if kind == "route"]
    events = [data for kind, data in writes if kind == "tool"]
    assert routes[0]["tool_name"] == name
    assert len(events) == 1
    assert events[0]["tool_name"] == name
    assert events[0]["run_id"] == result.run_id
    assert events[0]["status"] == "completed"
    assert events[0]["outcome"] == "success"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_stdio_logistics_with_local_mysql(monkeypatch):
    load_dotenv()
    monkeypatch.setenv("BUSINESS_DATABASE_TYPE", "mysql")
    tools = await load_order_tools()
    by_name = {tool.name: tool for tool in tools}
    async def query(order_id, phone):
        message = await by_name["get_logistics_status"].ainvoke({"type": "tool_call", "name": "get_logistics_status", "id": "mysql-read",
                                         "args": {"order_id": order_id, "phone_last4": phone}})
        return json.loads(message.content[0]["text"])
    valid = await query("ORD1001", "8821")
    wrong_phone = await query("ORD1001", "0000")
    missing_order = await query("ORD9999", "0000")
    assert valid["ok"] is True
    assert valid["status"] == "运输中"
    assert wrong_phone == missing_order
    assert wrong_phone["error_code"] == "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_calls_obey_same_limit_before_execution(monkeypatch, tmp_path):
    monkeypatch.setenv("BUSINESS_DATABASE_TYPE", "sqlite")
    monkeypatch.setenv("CUSTOMER_SUPPORT_DB_PATH", str(tmp_path / "mcp-limit.db"))
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "true")
    writes = []
    monkeypatch.setattr(trace_store, "create_agent_run", lambda **kw: None)
    monkeypatch.setattr(trace_store, "finish_agent_run", lambda **kw: None)
    monkeypatch.setattr(trace_store, "create_route_event", lambda **kw: None)
    monkeypatch.setattr(trace_store, "create_tool_event", lambda **kw: writes.append(kw))
    tools = await load_order_tools()
    local = [tool for tool in CUSTOMER_SUPPORT_TOOLS if tool.name not in EXPECTED_TOOLS]
    calls = [ToolCall(name="get_order_status", id=f"call-{i}",
                      args={"order_id": "ORD1001", "phone_last4": "8821"}) for i in range(6)]
    graph = build_customer_support_graph(FakeToolModel(responses=[AIMessage(content="", tool_calls=calls)]),
                                         tools=[*local, *tools])
    from langchain_core.messages import HumanMessage
    token = await trace_service.start_run(run_id="test-mcp-limit", thread_id="t", agent_id="customer-support")
    try:
        result = await graph.ainvoke({"messages": [HumanMessage(content="查询订单 ORD1001，手机号后四位 8821")]})
        assert result["messages"][-1].additional_kwargs["tool_call_limit_exceeded"] is True
        assert writes == []
    finally:
        await trace_service.finish_run(token, run_id="test-mcp-limit", status="completed")
