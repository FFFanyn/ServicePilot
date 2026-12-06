import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from pymysql.err import IntegrityError

import customer_support.confirmation as confirmation


def test_create_pending_action(monkeypatch):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    monkeypatch.setattr(confirmation, "_connect", lambda: connection)
    connection.__enter__.return_value = connection

    arguments = {
        "order_id": "ORD1001",
        "category": "物流异常",
        "summary": "测试创建待确认动作",
    }
    action = confirmation.create_pending_action(
        thread_id="learning-thread-001",
        user_id="learning-user-001",
        interrupt_id="interrupt-test-001",
        tool_name="create_support_ticket",
        arguments=arguments,
    )

    UUID(action["id"])
    assert action["status"] == "pending"
    assert action["arguments"] == arguments
    sql, params = cursor.execute.call_args.args
    assert "INSERT INTO pending_actions" in sql
    assert params[:5] == (
        action["id"], "learning-thread-001", "learning-user-001", "interrupt-test-001",
        "create_support_ticket",
    )
    assert action["interrupt_id"] == "interrupt-test-001"
    assert json.loads(params[5]) == arguments
    assert params[6] == "pending"
    assert params[7] - params[9] == timedelta(seconds=900)
    assert datetime.fromisoformat(action["expires_at"]) == params[7]
    connection.commit.assert_called_once()


def test_duplicate_interrupt_returns_existing_action(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.execute.side_effect = IntegrityError(1062, "Duplicate entry")
    monkeypatch.setattr(confirmation, "_connect", lambda: connection)

    arguments = {
        "order_id": "ORD1001",
        "category": "物流异常",
        "summary": "物流长时间未更新",
    }
    existing = {
        "id": "existing-action-001",
        "thread_id": "thread-001",
        "user_id": "user-001",
        "interrupt_id": "interrupt-001",
        "tool_name": "create_support_ticket",
        "arguments": arguments,
        "status": "pending",
        "expires_at": "2026-11-25T10:15:00",
    }
    lookup = MagicMock(return_value=existing)
    monkeypatch.setattr(confirmation, "get_action_by_interrupt_id", lookup)

    result = confirmation.create_pending_action(
        thread_id="thread-001",
        user_id="user-001",
        interrupt_id="interrupt-001",
        tool_name="create_support_ticket",
        arguments=arguments,
    )

    assert result == existing
    lookup.assert_called_once_with(thread_id="thread-001", interrupt_id="interrupt-001")
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_duplicate_interrupt_with_different_arguments_raises(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.execute.side_effect = IntegrityError(1062, "Duplicate entry")
    monkeypatch.setattr(confirmation, "_connect", lambda: connection)

    existing = {
        "id": "existing-action-001",
        "thread_id": "thread-001",
        "user_id": "user-001",
        "interrupt_id": "interrupt-001",
        "tool_name": "create_support_ticket",
        "arguments": {"order_id": "ORD1001"},
        "status": "pending",
        "expires_at": "2026-11-25T10:15:00",
    }
    monkeypatch.setattr(
        confirmation, "get_action_by_interrupt_id", lambda **kwargs: existing
    )

    with pytest.raises(ValueError, match="参数不一致"):
        confirmation.create_pending_action(
            thread_id="thread-001",
            user_id="user-001",
            interrupt_id="interrupt-001",
            tool_name="create_support_ticket",
            arguments={"order_id": "ORD1002"},
        )

    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
