"""Short-lived, action-bound approval credentials for the ticket executor."""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt

ISSUER = "ecommerce-support-confirmation"
AUDIENCE = "ticket-executor"


def _secret() -> str:
    secret = os.getenv("APPROVAL_SIGNING_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("APPROVAL_SIGNING_SECRET 必须至少包含 32 字节")
    return secret


def _arguments_hash(arguments: dict[str, Any]) -> str:
    encoded = json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def issue_approval_token(
    *, action_id: str, thread_id: str, user_id: str, arguments: dict[str, Any]
) -> str:
    ttl = int(os.getenv("APPROVAL_TOKEN_TTL_SECONDS", "60"))
    if not 1 <= ttl <= 300:
        raise ValueError("审批令牌有效期必须在 1 到 300 秒之间")
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": user_id,
            "thread_id": thread_id,
            "action_id": action_id,
            "tool_name": "create_support_ticket",
            "arguments_hash": _arguments_hash(arguments),
            "jti": uuid4().hex,
            "iat": now,
            "exp": now + timedelta(seconds=ttl),
        },
        _secret(),
        algorithm="HS256",
    )


def verify_approval_token(
    token: str, *, action_id: str, thread_id: str, user_id: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            _secret(),
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={
                "require": [
                    "iss",
                    "aud",
                    "sub",
                    "iat",
                    "exp",
                    "jti",
                    "action_id",
                    "thread_id",
                    "tool_name",
                    "arguments_hash",
                ]
            },
        )
    except jwt.InvalidTokenError as exc:
        raise ValueError("审批令牌无效或已过期") from exc
    expected = {
        "sub": user_id,
        "thread_id": thread_id,
        "action_id": action_id,
        "tool_name": "create_support_ticket",
        "arguments_hash": _arguments_hash(arguments),
    }
    if (
        any(claims.get(key) != value for key, value in expected.items())
        or not isinstance(claims["jti"], str)
        or not claims["jti"]
    ):
        raise ValueError("审批令牌与当前动作不匹配")
    return claims
