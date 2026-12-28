from __future__ import annotations

import json
from graphlib import TopologicalSorter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from orchestration.task_schema import Task


def validate_dependencies(tasks: list[Task]) -> None:
    items = {t.id: t for t in tasks}
    if len(items) != len(tasks) or sum(t.intent == "ticket" for t in tasks) > 1:
        raise ValueError("任务重复或涉及多个工单")
    for task in tasks:
        for parent in task.depends_on:
            if parent not in items or items[parent].intent in {"ticket", "other"}:
                raise ValueError("依赖来源无效")
        if task.when != "success":
            if len(task.depends_on) != 1:
                raise ValueError("条件必须有一个前置任务")
            source = items[task.depends_on[0]]
            allowed = {"order", "logistics"} if task.when == "delivered" else {"refund"}
            if source.intent not in allowed or (
                task.intent != "policy" and source.order_id.upper() != task.order_id.upper()
            ):
                raise ValueError("条件与前置任务不匹配")
    TopologicalSorter({t.id: t.depends_on for t in tasks}).prepare()


def payload(message) -> dict:
    if message is None or message.status == "error":
        return {}
    try:
        data = json.loads(message.text)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def dependency_status(task: Task, results: dict) -> str:
    for parent in task.depends_on:
        data = payload(results[parent])
        if data.get("ok") is not True and data.get("evidence_status") != "sufficient":
            return "前置任务未成功，未执行"
        if task.when == "delivered":
            if data.get("status") != "已签收":
                return "未确认已签收，未执行"
        elif task.when in {"eligible", "ineligible"}:
            order = data.get("order") or {}
            if (
                not isinstance(order, dict)
                or data.get("requires_manual_review")
                or (order.get("status") == "已签收" and order.get("delivered_days_ago") is None)
            ):
                return "退款资格待核实，未执行"
            if data.get("eligible") is not (task.when == "eligible"):
                if data.get("eligible") is True:
                    return "订单符合退款条件，未执行此操作。"
                if data.get("eligible") is False:
                    return "订单不符合退款条件，未执行此操作。"
                return "退款资格尚未确认，未执行此操作。"
    return ""
