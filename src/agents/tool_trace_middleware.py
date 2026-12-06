"""在工具调用结束时记录执行状态，不保存参数和结果。"""

import asyncio
import time

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage

from customer_support.trace_service import record_tool_call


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
        await record_tool_call(
            tool_name=tool_name, status="error", duration_ms=(time.perf_counter() - started_at) * 1000,
            error_type=type(error).__name__,
        )
        raise

    status = "error" if isinstance(result, ToolMessage) and result.status == "error" else "completed"
    await record_tool_call(
        tool_name=tool_name, status=status, duration_ms=(time.perf_counter() - started_at) * 1000,
    )
    return result
