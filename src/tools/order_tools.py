from langchain_core.tools import tool

import tools


@tool("get_order_status")
def get_order_status_tool(order_id: str, phone_last4: str) -> dict:
    """Get an ORD1001 or OL099422 order after phone-last-four verification."""
    return tools.get_order_status(order_id, phone_last4)
