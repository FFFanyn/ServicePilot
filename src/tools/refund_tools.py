from langchain_core.tools import tool

import tools


@tool("check_refund_eligibility")
def check_refund_eligibility_tool(order_id: str, phone_last4: str) -> dict:
    """Check an ORD or OL order against the demo seven-day refund policy."""
    return tools.refund_eligibility(order_id, phone_last4)
