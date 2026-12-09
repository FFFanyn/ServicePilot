"""加载本机隔离的只读物流 MCP 工具。"""

import asyncio
import os
import sys
from datetime import timedelta
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient

ROOT = Path(__file__).resolve().parents[2]


def logistics_enabled() -> bool:
    return os.getenv("MCP_LOGISTICS_ENABLED", "false").strip().lower() == "true"


async def load_logistics_tools():
    client = MultiServerMCPClient({"logistics": {
        "transport": "stdio",
        "command": sys.executable,
        "args": [str(ROOT / "src/mcp_services/logistics_server.py")],
        "cwd": str(ROOT),
        "env": {key: value for key, value in os.environ.items() if key in {
            "BUSINESS_DATABASE_TYPE", "CUSTOMER_SUPPORT_DB_PATH", "MYSQL_HOST", "MYSQL_PORT",
            "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE",
        }},
        "session_kwargs": {"read_timeout_seconds": timedelta(seconds=10)},
    }})
    async with asyncio.timeout(15):
        tools = await client.get_tools()
    if len(tools) != 1 or tools[0].name != "get_logistics_status":
        raise RuntimeError("物流 MCP 服务未提供预期工具")
    return tools
