"""在订单相关工具执行前检查参数是否由当前会话的用户提供。"""

import re

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import HumanMessage, ToolMessage

PROTECTED_TOOLS = {
    "get_order_status", "get_logistics_status", "check_refund_eligibility", "create_support_ticket",
}


def user_provided_order_credentials(messages, order_id: object, phone_last4: object) -> bool:
    if not isinstance(order_id, str) or not isinstance(phone_last4, str):
        return False
    if not re.fullmatch(r"(?:ORD|OL)\d{4,6}", order_id, re.IGNORECASE):
        return False
    if not re.fullmatch(r"[0-9]{4}", phone_last4):
        return False
    user_texts = [message.content for message in messages
                  if isinstance(message, HumanMessage) and isinstance(message.content, str)]
    order_pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(order_id) + r"(?![A-Za-z0-9])", re.IGNORECASE)
    has_order = any(order_pattern.search(text) for text in user_texts)
    phone_pattern = re.compile(
        r"(?:手机(?:号)?|尾号|后四位|后4位)[^\d]{0,8}" + re.escape(phone_last4) + r"(?!\d)"
    )
    bare_phone = re.compile(r"\s*(?:是|我的号码是)?\s*" + re.escape(phone_last4) + r"\s*[。.!！]?\s*")
    has_phone = any(phone_pattern.search(text) or bare_phone.fullmatch(text) for text in user_texts)
    return bool(has_order and has_phone)


@wrap_tool_call
async def order_input_guard(request, handler):
    call = request.tool_call
    if call.get("name") not in PROTECTED_TOOLS:
        return await handler(request)
    args = call.get("args") or {}
    messages = request.state.get("messages", []) if request.state else []
    if not isinstance(args, dict) or not user_provided_order_credentials(
        messages, args.get("order_id"), args.get("phone_last4")
    ):
        return ToolMessage(
            content="请先让用户提供订单号和手机号后四位，不能从示例、助手或工具结果推测。",
            tool_call_id=call["id"], status="error",
        )
    return await handler(request)
