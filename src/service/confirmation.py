"""工单人工确认、中断解析及审批令牌。"""
import json
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import Interrupt
from starlette.concurrency import run_in_threadpool

from customer_support.approval import issue_approval_token
from customer_support.confirmation import (
    create_pending_action,
    decide_pending_action,
    get_action_by_interrupt_id,
)

class TicketDecisionRequired(Exception):
    """
    用户尚未明确 确认或取消工单
    """


def _is_hitl_request(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("action_requests"), list)
        and bool(value["action_requests"])
    )


def _extract_ticket_interrupt(interrupt: Interrupt) -> dict[str, Any] | None:
    """提取单个创建工单中断的信息；其他中断返回 None。"""
    value = interrupt.value
    if not _is_hitl_request(value):
        return None

    actions = value["action_requests"]
    if len(actions) != 1:
        raise ValueError("暂不支持一次确认多个工具动作")

    action = actions[0]
    if not isinstance(action, dict):
        raise ValueError("人工确认动作格式不正确")
    if action.get("name") != "create_support_ticket":
        return None

    arguments = action.get("args")
    if not isinstance(arguments, dict):
        raise ValueError("创建工单的参数格式不正确")
    if not isinstance(interrupt.id, str) or not interrupt.id:
        raise ValueError("人工确认中断缺少有效 ID")

    return {
        "interrupt_id": interrupt.id,
        "tool_name": "create_support_ticket",
        "arguments": arguments,
    }

async def _save_ticket_interrupt(
    *,
    interrupt: Interrupt,
    config: RunnableConfig,
)->dict[str, Any] | None:
    """
    将创建工单的中断保存为PendingAction，并返回相关信息；
    若是其他中断返回 None。
    """
    ticket_interrupt_info = _extract_ticket_interrupt(interrupt)

    if ticket_interrupt_info is None:
        return None
    
    configurable = config.get("configurable") or {}
    thread_id = configurable.get("thread_id")
    user_id = configurable.get("user_id")

    if not thread_id or not user_id:
        raise ValueError("缺少 thread_id 或 user_id，无法保存工单中断")
    
    return await run_in_threadpool(
        create_pending_action,
        thread_id=thread_id,
        user_id=user_id,
        interrupt_id=ticket_interrupt_info["interrupt_id"],
        tool_name=ticket_interrupt_info["tool_name"],
        arguments=ticket_interrupt_info["arguments"],
    )   

def _parse_ticket_decision(message: str) -> str| None:
    """
    解析用户回复，转换为对工单的确认决定
    """
    normalized = message.strip().lower().rstrip("。！!")
    approve_words = {"确认", "同意", "批准", "执行", "好的", "是"}
    reject_words = {"取消", "拒绝", "不用了", "不", "否"}
    if normalized in approve_words:
        return "approve"
    elif normalized in reject_words:
        return "reject"
    else:
        return None


async def _decide_ticket_interrupt(
    *,
    interrupt: Interrupt,
    config: RunnableConfig,
    message: str,
) -> dict[str, Any] | None:
    """
    检查并保存用户对工单动作的确认决定
    字典表示状态更新成功，可用于构造恢复指令。
    None 表示用户输入不明确，不能恢复 Agent。
    """
    ticket_interrupt_info = _extract_ticket_interrupt(interrupt)

    if ticket_interrupt_info is None:
        return None

    decision = _parse_ticket_decision(message)
    if decision is None:
        return None

    configurable = config.get("configurable") or {}
    thread_id = configurable.get("thread_id")
    user_id = configurable.get("user_id")

    if not thread_id or not user_id:
        raise ValueError("缺少 thread_id 或 user_id，无法保存工单中断的决定")

    # 根据当前会话和中断 ID 查询对应的待确认动作。
    action = await run_in_threadpool(
        get_action_by_interrupt_id,
        thread_id=thread_id,
        interrupt_id=ticket_interrupt_info["interrupt_id"],
    )

    if action is None:
        raise ValueError("未找到对应的待确认动作，无法保存用户决定")
    
     # 确认数据库记录与当前中断一致。
    if (
        action["user_id"] != user_id
        or action["tool_name"] != ticket_interrupt_info["tool_name"]
        or action["arguments"] != ticket_interrupt_info["arguments"]
    ):
        raise ValueError("待确认动作与当前中断不一致")

    # 准备令牌时先检查密钥配置，避免批准后因配置缺失而无法执行。
    token = None
    if decision == "approve":
        token = issue_approval_token(
            action_id=action["id"], thread_id=thread_id, user_id=user_id,
            arguments=ticket_interrupt_info["arguments"],
        )

        # 服务可能在批准后、恢复图之前退出。仅恢复同一动作的批准结果；
        # 执行端仍以行锁和业务幂等键保证不重复创建工单。
        if action.get("status") in {"approved", "executed"}:
            return {"action_id": action["id"], "decision": decision, "approval_token": token}

    # 只有 pending 且未过期的动作才能更新。
    updated = await run_in_threadpool(
        decide_pending_action,
        action_id=action["id"],
        thread_id=thread_id,
        user_id=user_id,
        decision=decision,
    )

    if not updated:
        raise ValueError("待确认动作不存在、已过期或已经处理")

    return {
        "action_id": action["id"],
        "decision": decision,
        "approval_token": token,
    }


def _format_interrupt(value: Any) -> str:
    """Turn a structured tool approval request into a user-facing message."""
    if not _is_hitl_request(value):
        return str(value)

    actions = value["action_requests"]
    descriptions = []
    for action in actions:
        arguments = action["args"]
        if action["name"] == "create_support_ticket":
            arguments = {
                key: arguments.get(key) for key in ("order_id", "category", "summary")
            }
        descriptions.append(f"- `{action['name']}`：{json.dumps(arguments, ensure_ascii=False)}")
    return (
        "即将执行以下写操作：\n\n"
        + "\n".join(descriptions)
        + "\n\n请回复“确认”执行，或回复“取消”。"
    )


def _hitl_resume_value(message: str, value: Any) -> Any:
    """Map a chat confirmation to LangChain's structured HITL decision."""
    if not _is_hitl_request(value):
        return message

    normalized = message.strip().lower().rstrip("。！!")
    approve_words = {"确认", "同意", "批准", "执行", "好的", "是"}
    approved = normalized in approve_words
    decisions = []
    for _ in value["action_requests"]:
        if approved:
            decisions.append({"type": "approve"})
        else:
            decisions.append(
                {
                    "type": "reject",
                    "message": "用户未明确确认或已取消，本次写操作未执行。",
                }
            )
    return {"decisions": decisions}


