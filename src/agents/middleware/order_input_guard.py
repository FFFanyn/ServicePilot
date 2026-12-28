"""在订单相关工具执行前检查参数是否由当前会话的用户提供。"""

from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage

from orchestration.messages import user_provided_order_credentials

PROTECTED_TOOLS = {
    "get_order_status",
    "get_logistics_status",
    "check_refund_eligibility",
    "create_support_ticket",
}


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
            tool_call_id=call["id"],
            status="error",
        )
    return await handler(request)
