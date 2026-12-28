"""隔离追踪故障并通过异步上下文关联同一运行的路由事件。"""

import logging
import os
from contextvars import ContextVar, Token

from starlette.concurrency import run_in_threadpool

from infrastructure.repositories import traces as trace_store
from orchestration.router import RouteDecision

logger = logging.getLogger(__name__)
_current_run: ContextVar[str | None] = ContextVar("agent_trace_run_id", default=None)


def tracing_enabled() -> bool:
    configured = os.getenv("AGENT_TRACE_ENABLED")
    if configured is not None:
        return configured.strip().lower() == "true"
    return os.getenv("BUSINESS_DATABASE_TYPE", "sqlite").lower() == "mysql"


async def start_run(*, run_id: str, thread_id: str, agent_id: str) -> Token | None:
    if not tracing_enabled():
        return None
    try:
        await run_in_threadpool(
            trace_store.create_agent_run, run_id=run_id, thread_id=thread_id, agent_id=agent_id
        )
    except Exception as error:
        logger.warning("Agent 追踪创建失败：run_id=%s error_type=%s", run_id, type(error).__name__)
        return None
    return _current_run.set(run_id)


async def record_route(decision: RouteDecision) -> None:
    run_id = _current_run.get()
    if not run_id:
        return
    try:
        await run_in_threadpool(
            trace_store.create_route_event,
            run_id=run_id,
            intent=decision.intent,
            tool_name=decision.tool_name,
            reason=decision.reason,
        )
    except Exception as error:
        logger.warning(
            "Agent 路由追踪写入失败：run_id=%s error_type=%s", run_id, type(error).__name__
        )


async def record_tool_call(
    *,
    tool_name: str,
    status: str,
    duration_ms: float,
    error_type: str | None = None,
    outcome: str | None = None,
) -> None:
    """尽力记录当前运行的工具事件，不中断业务调用。"""
    run_id = _current_run.get()
    if not run_id:
        return
    try:
        await run_in_threadpool(
            trace_store.create_tool_event,
            run_id=run_id,
            tool_name=tool_name,
            status=status,
            duration_ms=duration_ms,
            error_type=error_type,
            outcome=outcome,
        )
    except Exception as error:
        logger.warning(
            "Agent 工具追踪写入失败：run_id=%s error_type=%s", run_id, type(error).__name__
        )


async def finish_run(
    token: Token | None, *, run_id: str, status: str, error_type: str | None = None
) -> None:
    if token is None:
        return
    _current_run.reset(token)
    try:
        await run_in_threadpool(
            trace_store.finish_agent_run, run_id=run_id, status=status, error_type=error_type
        )
    except Exception as error:
        logger.warning("Agent 追踪更新失败：run_id=%s error_type=%s", run_id, type(error).__name__)
