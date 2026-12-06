"""UTF-8 end-to-end checks against a running local DeepSeek service."""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
BASE_URL = os.getenv("AGENT_URL", "http://127.0.0.1:8080").rstrip("/")
ENDPOINT = f"{BASE_URL}/customer-support/invoke"


def ask(message: str, scenario: str) -> str:
    payload = json.dumps(
        {
            "message": message,
            "thread_id": f"local-{scenario}-{uuid4()}",
            "user_id": "local-e2e-user",
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if os.getenv("AUTH_SECRET"):
        headers["Authorization"] = "Bearer " + os.environ["AUTH_SECRET"]
    request = urllib.request.Request(
        ENDPOINT,
        data=payload,
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        result = json.loads(response.read().decode("utf-8"))
    return result["content"]


def check(name: str, answer: str, expected_terms: tuple[str, ...]) -> bool:
    passed = all(term in answer for term in expected_terms)
    print(f"[{'通过' if passed else '失败'}] {name}")
    print(answer)
    print()
    return passed


def main() -> int:
    order_answer = ask(
        "查询订单 OL099422，手机号后四位 3623，并告诉我物流是否延迟",
        "order",
    )
    policy_answer = ask(
        "七天无理由退款需要满足什么条件？请标注政策来源",
        "policy",
    )
    results = [
        check("DeepSeek → Function Calling → MySQL", order_answer, ("运输中", "延迟")),
        check(
            "DeepSeek → 强制政策路由 → BGE/Chroma RAG",
            policy_answer,
            ("customer_service_policy.md", "退款"),
        ),
    ]
    passed = sum(results)
    print(f"DeepSeek 本地端到端验收：{passed}/{len(results)} 项通过")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
