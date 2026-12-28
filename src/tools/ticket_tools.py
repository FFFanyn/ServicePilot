from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

import tools
from domain.ticket.service import submit_ticket


@tool("create_support_ticket")
def create_support_ticket_tool(
    order_id: str,
    phone_last4: str,
    category: str,
    summary: str,
    config: RunnableConfig,
) -> dict:
    """Create a support ticket after identity verification and human approval."""
    from infrastructure.repositories.mysql import execute_confirmed_ticket

    return submit_ticket(
        order_id,
        phone_last4,
        category,
        summary,
        config,
        get_order_status=tools.get_order_status,
        create_support_ticket=tools.create_support_ticket,
        execute_confirmed_ticket=execute_confirmed_ticket,
    )
