from datetime import UTC, datetime, timedelta

import jwt
import pytest

from customer_support.approval import issue_approval_token, verify_approval_token

@pytest.fixture(autouse=True)
def signing_secret(monkeypatch):
    monkeypatch.setenv("APPROVAL_SIGNING_SECRET", "test-secret-for-approval-token-123456789")


def test_token_is_bound_to_action_and_arguments():
    context = {"action_id": "a", "thread_id": "t", "user_id": "u", "arguments": {"order_id": "ORD1001"}}
    token = issue_approval_token(**context)
    assert verify_approval_token(token, **context)["jti"]
    with pytest.raises(ValueError, match="不匹配"):
        verify_approval_token(token, **{**context, "arguments": {"order_id": "ORD1002"}})
    with pytest.raises(ValueError, match="不匹配"):
        verify_approval_token(token, **{**context, "user_id": "other"})


def test_expired_and_tampered_tokens_are_rejected():
    context = {"action_id": "a", "thread_id": "t", "user_id": "u", "arguments": {}}
    token = issue_approval_token(**context)
    header, payload, signature = token.split(".")
    with pytest.raises(ValueError, match="无效或已过期"):
        verify_approval_token(f"{header}.{payload}.{('A' if signature[0] != 'A' else 'B') + signature[1:]}", **context)
    claims = jwt.decode(token, options={"verify_signature": False})
    claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    expired = jwt.encode(claims, "test-secret-for-approval-token-123456789", algorithm="HS256")
    with pytest.raises(ValueError, match="无效或已过期"):
        verify_approval_token(expired, **context)


def test_missing_secret_fails_closed(monkeypatch):
    monkeypatch.delenv("APPROVAL_SIGNING_SECRET")
    with pytest.raises(ValueError, match="APPROVAL_SIGNING_SECRET"):
        issue_approval_token(action_id="a", thread_id="t", user_id="u", arguments={})
