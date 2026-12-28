"""加载本机只读订单 MCP 服务的工具。"""

import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient

ROOT = Path(__file__).resolve().parents[3]
EXPECTED_TOOLS = {"get_order_status", "get_logistics_status", "check_refund_eligibility"}


def orders_enabled() -> bool:
    value = os.getenv("MCP_ORDERS_ENABLED")
    if value is None:
        value = os.getenv("MCP_LOGISTICS_ENABLED", "false")
    return value.strip().lower() == "true"


async def load_order_tools():
    client = MultiServerMCPClient(
        {
            "orders": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(ROOT / "src/infrastructure/mcp/order_server.py")],
                "cwd": str(ROOT),
                "env": {
                    key: value
                    for key, value in os.environ.items()
                    if key
                    in {
                        "BUSINESS_DATABASE_TYPE",
                        "CUSTOMER_SUPPORT_DB_PATH",
                        "MYSQL_HOST",
                        "MYSQL_PORT",
                        "MYSQL_USER",
                        "MYSQL_PASSWORD",
                        "MYSQL_DATABASE",
                    }
                },
                "session_kwargs": {"read_timeout_seconds": timedelta(seconds=10)},
            }
        }
    )
    async with asyncio.timeout(15):
        tools = await client.get_tools()
    names = [tool.name for tool in tools]
    if len(names) != len(EXPECTED_TOOLS) or set(names) != EXPECTED_TOOLS:
        raise RuntimeError("订单 MCP 服务未提供预期的三个工具")
    return tools
