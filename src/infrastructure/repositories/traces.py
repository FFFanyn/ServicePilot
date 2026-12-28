"""Agent 运行和路由事件的 MySQL 持久化。"""

from infrastructure.repositories.mysql import _connect


def create_agent_run(*, run_id: str, thread_id: str, agent_id: str) -> None:
    if not run_id or not thread_id or not agent_id:
        raise ValueError("run_id、thread_id 和 agent_id 不能为空")
    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO agent_runs (run_id, thread_id, agent_id, status, started_at) "
                    "VALUES (%s, %s, %s, 'running', UTC_TIMESTAMP(6))",
                    (run_id, thread_id, agent_id),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def finish_agent_run(*, run_id: str, status: str, error_type: str | None = None) -> None:
    if status not in {"completed", "interrupted", "failed", "cancelled"}:
        raise ValueError(f"不支持的结束状态：{status}")
    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE agent_runs SET status = %s, finished_at = UTC_TIMESTAMP(6), "
                    "error_type = %s WHERE run_id = %s AND status = 'running'",
                    (status, error_type, run_id),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def create_route_event(*, run_id: str, intent: str, tool_name: str | None, reason: str) -> None:
    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO agent_run_events (run_id, event_type, intent, tool_name, reason, created_at) "
                    "VALUES (%s, 'route_decision', %s, %s, %s, UTC_TIMESTAMP(6))",
                    (run_id, intent, tool_name, reason),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def create_tool_event(
    *,
    run_id: str,
    tool_name: str,
    status: str,
    duration_ms: float,
    error_type: str | None = None,
    outcome: str | None = None,
) -> None:
    """只记录工具执行状态与耗时，不保存工具参数或结果。"""
    if status not in {"completed", "error", "cancelled"}:
        raise ValueError(f"不支持的工具事件状态：{status}")
    if duration_ms < 0:
        raise ValueError("duration_ms 不能小于 0")
    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO agent_run_events "
                    "(run_id, event_type, tool_name, status, duration_ms, error_type, outcome, created_at) "
                    "VALUES (%s, 'tool_call', %s, %s, %s, %s, %s, UTC_TIMESTAMP(6))",
                    (run_id, tool_name, status, duration_ms, error_type, outcome),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
