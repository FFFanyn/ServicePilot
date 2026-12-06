"""Check local service readiness and pages without invoking an LLM."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    base_url = os.getenv("AGENT_URL", "http://127.0.0.1:8080").rstrip("/")
    headers = {}
    if os.getenv("AUTH_SECRET"):
        headers["Authorization"] = "Bearer " + os.environ["AUTH_SECRET"]
    results = []
    with httpx.Client(headers=headers, timeout=10) as client:
        try:
            response = client.get(f"{base_url}/ready")
            response.raise_for_status()
            ready = response.json()
            results.append(ready.get("status") == "ready")
            print(f"后端就绪：{ready}")
        except (httpx.HTTPError, ValueError) as error:
            print(f"后端就绪检查失败：{error}")
            return 1
        checks = [("聊天页面", "http://127.0.0.1:8501/_stcore/health")]
        if ready.get("backend") == "mysql":
            checks.extend(
                [
                    ("MySQL 表接口", f"{base_url}/database/tables"),
                    ("只读浏览器", "http://127.0.0.1:8081/_stcore/health"),
                ]
            )
        for name, url in checks:
            try:
                response = client.get(url)
                response.raise_for_status()
                if name == "MySQL 表接口":
                    passed = "olist_orders" in response.json().get("tables", [])
                else:
                    passed = response.text.strip() == "ok"
                print(f"{name}：{'通过' if passed else '失败'}")
                results.append(passed)
            except (httpx.HTTPError, ValueError) as error:
                print(f"{name}：失败，{error}")
                results.append(False)
    print(f"本地验收：{sum(results)}/{len(results)} 项通过")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
