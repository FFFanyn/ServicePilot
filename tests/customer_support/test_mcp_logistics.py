from unittest.mock import AsyncMock, Mock

import pytest

from customer_support.mcp_orders import load_order_tools, orders_enabled
from mcp_services import order_server


def test_logistics_uses_existing_identity_check_and_limits_fields(monkeypatch):
    lookup = Mock(return_value={"ok": True, "order_id": "ORD1001", "status": "运输中", "phone_last4": "8821"})
    monkeypatch.setattr(order_server, "query_order", lookup)
    result = order_server.get_logistics_status("ORD1001", "8821")
    lookup.assert_called_once_with("ORD1001", "8821")
    assert result == {"ok": True, "order_id": "ORD1001", "status": "运输中"}


def test_logistics_failures_use_same_response(monkeypatch):
    monkeypatch.setattr(order_server, "query_order", lambda *args: {"ok": False})
    assert order_server.get_logistics_status("ORD1001", "0000") == order_server.get_logistics_status("UNKNOWN", "0000")


def test_logistics_dependency_failure_hides_details(monkeypatch):
    def fail(*args):
        raise ConnectionError("sensitive connection detail")
    monkeypatch.setattr(order_server, "query_order", fail)
    result = order_server.get_logistics_status("ORD1001", "8821")
    assert result["error_code"] == "ORDER_SERVICE_UNAVAILABLE"
    assert "sensitive" not in str(result)


@pytest.mark.asyncio
async def test_tool_discovery_error_is_not_silently_ignored(monkeypatch):
    fake = Mock()
    fake.get_tools = AsyncMock(side_effect=TimeoutError("private"))
    monkeypatch.setattr("customer_support.mcp_orders.MultiServerMCPClient", lambda _: fake)
    with pytest.raises(TimeoutError):
        await load_order_tools()


def test_refund_tool_delegates_to_existing_business_rule(monkeypatch):
    lookup = Mock(return_value={"ok": True, "eligible": False, "reason": "尚未签收"})
    monkeypatch.setattr(order_server, "refund_eligibility", lookup)
    assert order_server.check_refund_eligibility("ORD1001", "8821")["eligible"] is False
    lookup.assert_called_once_with("ORD1001", "8821")


@pytest.mark.parametrize("tool_name", ["get_order_status", "get_logistics_status", "check_refund_eligibility"])
def test_each_tool_preserves_uniform_identity_failure(monkeypatch, tool_name):
    monkeypatch.setattr(order_server, "query_order", lambda *args: {"ok": False})
    monkeypatch.setattr(order_server, "refund_eligibility", lambda *args: {"ok": False})
    tool = getattr(order_server, tool_name)
    assert tool("ORD1001", "0000") == tool("ORD9999", "0000")


def test_order_switch_has_precedence_and_old_switch_is_supported(monkeypatch):
    monkeypatch.delenv("MCP_ORDERS_ENABLED", raising=False)
    monkeypatch.setenv("MCP_LOGISTICS_ENABLED", "true")
    assert orders_enabled()
    monkeypatch.setenv("MCP_ORDERS_ENABLED", "false")
    assert not orders_enabled()


@pytest.mark.asyncio
async def test_discovery_rejects_duplicate_or_missing_tools(monkeypatch):
    fake = Mock()
    fake.get_tools = AsyncMock(return_value=[Mock(name="a"), Mock(name="b"), Mock(name="c")])
    for tool in fake.get_tools.return_value:
        tool.name = "get_order_status"
    monkeypatch.setattr("customer_support.mcp_orders.MultiServerMCPClient", lambda _: fake)
    with pytest.raises(RuntimeError, match="三个工具"):
        await load_order_tools()
