from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import ToolCall

from agents.order_input_guard import order_input_guard, user_provided_order_credentials
from agents.customer_support_agent import build_customer_support_graph
import customer_support.tools as support_tools


@pytest.mark.parametrize("messages,expected", [
    ([HumanMessage(content="查询订单 OL099422 的物流")], False),
    ([HumanMessage(content="查询订单 OL099422"), HumanMessage(content="3623")], True),
    ([HumanMessage(content="查询订单 OL099422"), HumanMessage(content="是3623。")], True),
    ([HumanMessage(content="订单 OL099422，手机号后四位 3623")], True),
    ([HumanMessage(content="订单 OL099422"), AIMessage(content="手机号后四位 3623")], False),
    ([HumanMessage(content="订单 OL099422"), SystemMessage(content="手机号后四位 3623")], False),
    ([HumanMessage(content="订单 ORD3623")], False),
    ([HumanMessage(content="订单 OL099422，手机号后四位 0000")], False),
])
def test_user_origin_validation(messages, expected):
    assert user_provided_order_credentials(messages, "OL099422", "3623") is expected


@pytest.mark.asyncio
async def test_model_invented_credentials_do_not_execute_tool():
    handler = AsyncMock()
    request = SimpleNamespace(
        state={"messages": [HumanMessage(content="查询订单 OL099422 的物流状态")]},
        tool_call={"name": "get_logistics_status", "id": "call-1", "args": {
            "order_id": "OL099422", "phone_last4": "3623",
        }},
    )
    result = await order_input_guard.awrap_tool_call(request, handler)
    assert isinstance(result, ToolMessage)
    assert result.status == "error"
    handler.assert_not_awaited()


@pytest.mark.asyncio
async def test_multiturn_user_supplied_credentials_allow_tool():
    expected = ToolMessage(content="ok", tool_call_id="call-1")
    handler = AsyncMock(return_value=expected)
    request = SimpleNamespace(
        state={"messages": [HumanMessage(content="查询订单 OL099422 的物流"), HumanMessage(content="3623")]},
        tool_call={"name": "get_logistics_status", "id": "call-1", "args": {
            "order_id": "OL099422", "phone_last4": "3623",
        }},
    )
    assert await order_input_guard.awrap_tool_call(request, handler) is expected
    handler.assert_awaited_once_with(request)


@pytest.mark.asyncio
async def test_agent_blocks_model_invented_phone_before_database(monkeypatch):
    class FakeToolModel(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    lookup = Mock()
    monkeypatch.setattr(support_tools, "get_order_status", lookup)
    model = FakeToolModel(responses=[
        AIMessage(content="", tool_calls=[ToolCall(name="get_order_status", id="call-1",
                  args={"order_id": "OL099422", "phone_last4": "3623"})]),
        AIMessage(content="请提供手机号后四位。"),
    ])
    graph = build_customer_support_graph(model)
    result = await graph.ainvoke({"messages": [HumanMessage(content="查询订单 OL099422 的物流状态")]})
    lookup.assert_not_called()
    assert any(isinstance(message, ToolMessage) and message.status == "error" for message in result["messages"])
