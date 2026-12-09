"""在工具调用结束时记录执行状态，不保存参数和结果。"""

import asyncio
import logging
import time

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage

from customer_support.trace_service import record_tool_call
from customer_support.tool_result import classify_tool_result
from customer_support.tool_error import classify_tool_error

logger = logging.getLogger(__name__)


@wrap_tool_call
async def tool_trace_middleware(request, handler):
    tool_name = request.tool_call.get("name") or "unknown"
    started_at = time.perf_counter()
    try:
        result = await handler(request)
    except asyncio.CancelledError:
        await record_tool_call(
            tool_name=tool_name, status="cancelled", duration_ms=(time.perf_counter() - started_at) * 1000,
        )
        raise
    except Exception as error:
        outcome = classify_tool_error(error)
        await record_tool_call(
            tool_name=tool_name, status="error", duration_ms=(time.perf_counter() - started_at) * 1000,
            error_type=type(error).__name__, outcome=outcome,
        )
        raise

    if isinstance(result, ToolMessage) and result.status == "error":
        status = "error"
        outcome = "unknown"
    elif isinstance(result, ToolMessage):
        status = "completed"
        outcome = classify_tool_result(result.content)
    else:
        status = "completed"
        outcome = "unknown"

    logger.info(
        "工具调用结果：tool=%s status=%s outcome=%s",
        tool_name,
        status,
        outcome,
    )
    await record_tool_call(
        tool_name=tool_name, status=status, duration_ms=(time.perf_counter() - started_at) * 1000,
        outcome=outcome,
    )
    return result
