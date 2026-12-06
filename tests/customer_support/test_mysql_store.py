from customer_support.mysql_store import _created_at_for_display
import json
from unittest.mock import MagicMock

import pytest
import customer_support.mysql_store as mysql_store


@pytest.fixture(autouse=True)
def approval_for_transaction_tests(monkeypatch):
    monkeypatch.setattr("customer_support.approval.verify_approval_token", lambda *args, **kwargs: {"jti": "test-jti", "exp": 2000000000})


def test_created_at_for_display_converts_legacy_naive_utc() -> None:
    assert _created_at_for_display("2026-07-21 09:33:07.203970") == "2026-07-21 17:33:07"


def test_created_at_for_display_converts_explicit_utc_offset() -> None:
    assert (
        _created_at_for_display("2026-07-21T09:33:07.203970+00:00")
        == "2026-07-21 17:33:07"
    )


def test_created_at_for_display_preserves_unknown_value() -> None:
    assert _created_at_for_display("unknown") == "unknown"


@pytest.mark.parametrize("order_id", ["ORD1001", "OL099422"])
def test_confirmed_ticket_commits_ticket_and_result_together(monkeypatch, order_id):
    args = {"order_id": order_id, "phone_last4": "8821", "category": "物流异常", "summary": "延迟"}
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    connection.__enter__.return_value = connection
    cursor.fetchone.return_value = {"thread_id": "thread", "user_id": "user", "tool_name": "create_support_ticket", "arguments_json": json.dumps(args), "status": "approved", "result_json": None}
    cursor.rowcount = 1
    monkeypatch.setattr(mysql_store, "_connect", lambda: connection)
    insert = MagicMock(return_value={"ok": True, "ticket_id": "ticket-1", "status": "待处理", "duplicate": False})
    monkeypatch.setattr(mysql_store, "_insert_support_ticket", insert)
    result = mysql_store.execute_confirmed_ticket(action_id="action-1", thread_id="thread", user_id="user", arguments=args, approval_token="test")
    assert result["ticket_id"] == "ticket-1"
    assert insert.call_args.args[-1] == "action:action-1"
    assert "UPDATE pending_actions" in cursor.execute.call_args.args[0]
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()


def test_confirmed_ticket_rolls_back_if_result_update_fails(monkeypatch):
    args = {"order_id": "ORD1001", "phone_last4": "8821", "category": "物流异常", "summary": "延迟"}
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = {"thread_id": "thread", "user_id": "user", "tool_name": "create_support_ticket", "arguments_json": json.dumps(args), "status": "approved", "result_json": None}
    cursor.rowcount = 0
    monkeypatch.setattr(mysql_store, "_connect", lambda: connection)
    monkeypatch.setattr(mysql_store, "_insert_support_ticket", lambda *args: {"ok": True, "ticket_id": "ticket-1"})
    with pytest.raises(RuntimeError, match="状态更新失败"):
        mysql_store.execute_confirmed_ticket(action_id="action-1", thread_id="thread", user_id="user", arguments=args, approval_token="test")
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_executed_action_returns_existing_result_without_new_ticket(monkeypatch):
    args = {"order_id": "ORD1001", "phone_last4": "8821", "category": "物流异常", "summary": "延迟"}
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = {"thread_id": "thread", "user_id": "user", "tool_name": "create_support_ticket", "arguments_json": json.dumps(args), "status": "executed", "result_json": json.dumps({"ok": True, "ticket_id": "ticket-1"})}
    monkeypatch.setattr(mysql_store, "_connect", lambda: connection)
    insert = MagicMock()
    monkeypatch.setattr(mysql_store, "_insert_support_ticket", insert)
    result = mysql_store.execute_confirmed_ticket(action_id="action-1", thread_id="thread", user_id="user", arguments=args, approval_token="test")
    assert result["ticket_id"] == "ticket-1"
    insert.assert_not_called()
