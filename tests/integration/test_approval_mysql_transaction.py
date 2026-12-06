"""真实 MySQL 测试：只使用连接私有的临时表，不写入项目业务表。"""

import json
from contextlib import contextmanager

import pytest

from customer_support.approval import issue_approval_token
from customer_support import mysql_store


@pytest.mark.integration
def test_real_mysql_transaction_and_replay(monkeypatch):
    from dotenv import load_dotenv

    load_dotenv()
    monkeypatch.setenv("APPROVAL_SIGNING_SECRET", "integration-test-signing-secret-123456789")
    connection = mysql_store._connect()

    @contextmanager
    def same_connection():
        yield connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("CREATE TEMPORARY TABLE pending_actions (id VARCHAR(36) PRIMARY KEY, thread_id VARCHAR(128), user_id VARCHAR(128), tool_name VARCHAR(100), arguments_json JSON, status VARCHAR(24), result_json JSON NULL, updated_at DATETIME(6)) ENGINE=InnoDB")
            cursor.execute("CREATE TEMPORARY TABLE consumed_approval_tokens (jti VARCHAR(64) PRIMARY KEY, action_id CHAR(36), expires_at DATETIME(6), consumed_at DATETIME(6)) ENGINE=InnoDB")
            cursor.execute("CREATE TEMPORARY TABLE orders (id VARCHAR(32) PRIMARY KEY) ENGINE=InnoDB")
            cursor.execute("CREATE TEMPORARY TABLE support_tickets (id VARCHAR(32) PRIMARY KEY, order_id VARCHAR(32), category VARCHAR(100), summary TEXT, status VARCHAR(32), idempotency_key VARCHAR(255) UNIQUE, created_at VARCHAR(40)) ENGINE=InnoDB")
            args = {"order_id": "ORD1001", "phone_last4": "8821", "category": "物流异常", "summary": "隔离测试"}
            cursor.execute("INSERT INTO orders VALUES ('ORD1001')")
            cursor.execute("INSERT INTO pending_actions (id,thread_id,user_id,tool_name,arguments_json,status) VALUES (%s,%s,%s,%s,%s,%s)", ("action-1", "thread-1", "user-1", "create_support_ticket", json.dumps(args), "approved"))
        connection.commit()
        monkeypatch.setattr(mysql_store, "_connect", same_connection)
        context = {"action_id": "action-1", "thread_id": "thread-1", "user_id": "user-1", "arguments": args}
        token = issue_approval_token(**context)
        result = mysql_store.execute_confirmed_ticket(**context, approval_token=token)
        assert result["ok"]
        with pytest.raises(ValueError, match="令牌已使用"):
            mysql_store.execute_confirmed_ticket(**context, approval_token=token)
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM support_tickets")
            assert cursor.fetchone()["n"] == 1
            cursor.execute("SELECT status, result_json FROM pending_actions WHERE id = 'action-1'")
            action = cursor.fetchone()
            assert action["status"] == "executed"
            assert json.loads(action["result_json"])["ticket_id"] == result["ticket_id"]

        # 工单插入后模拟失败，验证工单和令牌消费均被回滚。
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO pending_actions (id,thread_id,user_id,tool_name,arguments_json,status) VALUES (%s,%s,%s,%s,%s,%s)", ("action-2", "thread-1", "user-1", "create_support_ticket", json.dumps(args), "approved"))
        connection.commit()
        original_insert = mysql_store._insert_support_ticket

        def fail_after_insert(*insert_args):
            original_insert(*insert_args)
            raise RuntimeError("模拟写入结果前失败")

        monkeypatch.setattr(mysql_store, "_insert_support_ticket", fail_after_insert)
        context["action_id"] = "action-2"
        with pytest.raises(RuntimeError, match="模拟写入结果前失败"):
            mysql_store.execute_confirmed_ticket(**context, approval_token=issue_approval_token(**context))
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS n FROM support_tickets")
            assert cursor.fetchone()["n"] == 1
            cursor.execute("SELECT COUNT(*) AS n FROM consumed_approval_tokens")
            assert cursor.fetchone()["n"] == 1
            cursor.execute("SELECT status FROM pending_actions WHERE id = 'action-2'")
            assert cursor.fetchone()["status"] == "approved"
    finally:
        connection.close()
