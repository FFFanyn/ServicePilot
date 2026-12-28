"""工单身份、审批与幂等策略，存储操作由调用方注入。"""

import hashlib


def submit_ticket(
    order_id,
    phone_last4,
    category,
    summary,
    config,
    *,
    get_order_status,
    create_support_ticket,
    execute_confirmed_ticket,
):
    order = get_order_status(order_id, phone_last4)
    if not order["ok"]:
        return order
    context = config.get("configurable") or {}
    action_id = context.get("confirmed_action_id")
    if context.get("require_ticket_approval") and (
        not action_id or not context.get("approval_token")
    ):
        raise ValueError("创建工单需要有效的审批令牌")
    if action_id:
        if not context.get("approval_token"):
            raise ValueError("创建工单需要有效的审批令牌")

        return execute_confirmed_ticket(
            action_id=action_id,
            thread_id=context["thread_id"],
            user_id=context["user_id"],
            approval_token=context["approval_token"],
            arguments={
                "order_id": order_id,
                "phone_last4": phone_last4,
                "category": category,
                "summary": summary,
            },
        )
    fingerprint = hashlib.sha256(
        f"{order_id.upper()}:{category.strip()}:{summary.strip()}".encode()
    ).hexdigest()[:16]
    return create_support_ticket(
        order_id=order_id,
        category=category,
        summary=summary,
        idempotency_key=f"agent-{fingerprint}",
    )
