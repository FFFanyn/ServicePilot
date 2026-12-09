from unittest.mock import AsyncMock, Mock

import pytest

from customer_support.mcp_logistics import load_logistics_tools
from mcp_services import logistics_server


def test_logistics_uses_existing_identity_check_and_limits_fields(monkeypatch):
    lookup = Mock(return_value={"ok": True, "order_id": "ORD1001", "status": "运输中", "phone_last4": "8821"})
    monkeypatch.setattr(logistics_server, "get_order_status", lookup)
    result = logistics_server.get_logistics_status("ORD1001", "8821")
    lookup.assert_called_once_with("ORD1001", "8821")
    assert result == {"ok": True, "order_id": "ORD1001", "status": "运输中"}


def test_logistics_failures_use_same_response(monkeypatch):
    monkeypatch.setattr(logistics_server, "get_order_status", lambda *args: {"ok": False})
    assert logistics_server.get_logistics_status("ORD1001", "0000") == logistics_server.get_logistics_status("UNKNOWN", "0000")


def test_logistics_dependency_failure_hides_details(monkeypatch):
    def fail(*args):
        raise ConnectionError("sensitive connection detail")
    monkeypatch.setattr(logistics_server, "get_order_status", fail)
    result = logistics_server.get_logistics_status("ORD1001", "8821")
    assert result["error_code"] == "LOGISTICS_UNAVAILABLE"
    assert "sensitive" not in str(result)


@pytest.mark.asyncio
async def test_tool_discovery_error_is_not_silently_ignored(monkeypatch):
    fake = Mock()
    fake.get_tools = AsyncMock(side_effect=TimeoutError("private"))
    monkeypatch.setattr("customer_support.mcp_logistics.MultiServerMCPClient", lambda _: fake)
    with pytest.raises(TimeoutError):
        await load_logistics_tools()
