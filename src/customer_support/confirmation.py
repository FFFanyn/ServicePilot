"""待确认动作管理模块。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4
from pymysql.err import IntegrityError

from customer_support.mysql_store import _connect


def create_pending_action(
    *,
    thread_id: str,
    user_id: str,
    interrupt_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    ttl_seconds: int = 900,
) -> dict[str, Any]:
    """
    创建一条待确认动作，并返回动作的基本信息。
    thread_id: 会话ID
    user_id: 用户 ID
    interrupt_id: LangGraph 中断 ID
    tool_name: 工具名称
    arguments: 工具参数
    ttl_seconds: 待确认动作的有效期，单位为秒，默认15分钟
    """
    if not thread_id or not user_id or not interrupt_id or not tool_name:
        raise ValueError("thread_id、user_id、interrupt_id 和 tool_name 不能为空")

    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds 必须大于 0")

    action_id = str(uuid4()) # 每次创建待确认动作时，生成一个独立编号

    # MySQL DATETIME 不保存时区。此处统一保存 UTC 的无时区时间；
    now = datetime.now(UTC).replace(tzinfo=None)
    expires_at = now + timedelta(seconds=ttl_seconds)

    arguments_json = json.dumps(arguments, ensure_ascii=False)

    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO pending_actions (
                        id,
                        thread_id,
                        user_id,
                        interrupt_id,
                        tool_name,
                        arguments_json,
                        status,
                        expires_at,
                        result_json,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        action_id,
                        thread_id,
                        user_id,
                        interrupt_id,
                        tool_name,
                        arguments_json,
                        "pending",
                        expires_at,
                        None,
                        now,
                        now,
                    ),
                )

            connection.commit()

        except IntegrityError as exc:
            # 插入失败，先回滚当前事务
            connection.rollback()

            # 1062 是 MySQL 的 唯一键重复 错误码
            if not exc.args or exc.args[0]!=1062: 
                raise
            existing = get_action_by_interrupt_id(
                thread_id=thread_id, 
                interrupt_id=interrupt_id
            )

            if existing is None:
                raise

            if (
                existing["user_id"] != user_id
                or existing["tool_name"] != tool_name
                or existing["arguments"] != arguments
            ):
                raise ValueError(
                    "相同中断 ID 对应的用户、工具或参数不一致"
                ) from exc

            return existing

        except Exception:
            connection.rollback()
            raise



    return {
        "id": action_id,
        "thread_id": thread_id,
        "user_id": user_id,
        "interrupt_id": interrupt_id,
        "tool_name": tool_name,
        "arguments": arguments,
        "status": "pending", # 初始状态为等待确认
        "expires_at": expires_at.isoformat(), #对 datetime 对象调用 isoformat()，会返回一个表示日期和时间的字符串
    }

def get_action_by_interrupt_id(
    *,
    thread_id: str,
    interrupt_id: str
) -> dict[str, Any] | None:
    """
    根据会话ID和中断ID查询已有的待确认动作
    按 LangGraph 的会话 ID 和中断 ID 查询。
    """
    with _connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id,
                    thread_id,
                    user_id,
                    interrupt_id,
                    tool_name,
                    arguments_json,
                    status,
                    expires_at
                FROM pending_actions
                WHERE thread_id = %s AND interrupt_id = %s
                """,
                (thread_id, interrupt_id)
            )
            row = cursor.fetchone()
    if row is None:
        return None
    
    return {
        "id": row["id"],
        "thread_id": row["thread_id"],
        "user_id": row["user_id"],
        "interrupt_id": row["interrupt_id"],
        "tool_name": row["tool_name"],
        "arguments": json.loads(row["arguments_json"]),
        "status": row["status"],
        "expires_at": row["expires_at"].isoformat(),
    }

def get_pending_action(action_id: str) -> dict[str, Any] | None:
    """根据动作 ID 查询待确认状态。

    如果记录不存在，返回 None。
    """
    with _connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id,
                    thread_id,
                    user_id,
                    tool_name,
                    arguments_json,
                    status,
                    expires_at,
                    result_json,
                    created_at,
                    updated_at
                FROM pending_actions
                WHERE id = %s
                """,
                (action_id,),
            )

            row = cursor.fetchone()

    if row is None:
        return None

    return {
        "id": row["id"],
        "thread_id": row["thread_id"],
        "user_id": row["user_id"],
        "tool_name": row["tool_name"],
        "arguments": json.loads(row["arguments_json"]),
        "status": row["status"],
        "expires_at": row["expires_at"].isoformat(),
        "result": (
            json.loads(row["result_json"])
            if row["result_json"] is not None
            else None
        ),
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


def decide_pending_action(
    *,
    action_id: str,
    thread_id: str,
    user_id: str,
    decision: str,
) -> bool:
    """确认或取消待确认动作。

    decision:
        approve：用户确认
        reject：用户取消

    返回值：
        True：状态更新成功
        False：动作不存在，或不满足更新条件
    """
    if decision not in {"approve", "reject"}:
        raise ValueError("decision 必须是 approve 或 reject")

    if not action_id or not thread_id or not user_id:
        raise ValueError("action_id、thread_id 和 user_id 不能为空")

    # 将用户选择转换为数据库状态
    new_status = "approved" if decision == "approve" else "rejected"

    # 与创建动作时保持一致：使用不带时区信息的 UTC 时间。
    now = datetime.now(UTC).replace(tzinfo=None)

    with _connect() as connection:
        try:
            with connection.cursor() as cursor:
                affected_rows = cursor.execute(
                    """
                    UPDATE pending_actions
                    SET status = %s,
                        updated_at = %s
                    WHERE id = %s
                      AND thread_id = %s
                      AND user_id = %s
                      AND status = 'pending'
                      AND expires_at > %s
                    """,
                    (
                        new_status,
                        now,
                        action_id,
                        thread_id,
                        user_id,
                        now,
                    ),
                )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

    return affected_rows == 1


def list_pending_actions(
    *,
    thread_id: str,
    user_id: str,
) -> list[dict[str, Any]]:
    """查询某个会话中尚未确认的动作。"""
    with _connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id,
                    thread_id,
                    user_id,
                    tool_name,
                    status,
                    expires_at
                FROM pending_actions
                WHERE thread_id = %s
                  AND user_id = %s
                  AND status = 'pending'
                ORDER BY created_at
                """,
                (thread_id, user_id),
            )

            rows = cursor.fetchall()

    return [
        {
            "id": row["id"],
            "thread_id": row["thread_id"],
            "user_id": row["user_id"],
            "tool_name": row["tool_name"],
            "status": row["status"],
            "expires_at": row["expires_at"].isoformat(),
        }
        for row in rows
    ]
