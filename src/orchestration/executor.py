"""工具实际由 LangGraph 执行。这里处理读取超时和异常隔离。"""

import asyncio
import logging

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage

from orchestration.messages import PREFIX
from orchestration.task_schema import TOOLS

logger = logging.getLogger(__name__)


@wrap_tool_call
async def isolate_read_failure(request, handler):
    call = request.tool_call
    if not (call.get("id") or "").startswith(PREFIX) or call["name"] == TOOLS["ticket"]:
        return await handler(request)
    try:
        async with asyncio.timeout(30):
            return await handler(request)
    except Exception as error:
        logger.warning("多意图读取失败：%s %s", call["name"], type(error).__name__)
        return ToolMessage(
            content="查询失败，请稍后重试。",
            status="error",
            name=call["name"],
            tool_call_id=call["id"],
        )
