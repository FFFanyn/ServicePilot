"""客服工具注册表与默认业务端口。"""

from infrastructure.repositories.orders import (
    create_support_ticket as create_support_ticket,
)
from infrastructure.repositories.orders import (
    get_order_status as get_order_status,
)
from infrastructure.repositories.orders import (
    refund_eligibility as refund_eligibility,
)
from rag.policy import search_policy as search_policy
from tools.order_tools import get_order_status_tool
from tools.policy_tools import search_policy_tool
from tools.refund_tools import check_refund_eligibility_tool
from tools.ticket_tools import create_support_ticket_tool

CUSTOMER_SUPPORT_TOOLS = [
    search_policy_tool,
    get_order_status_tool,
    check_refund_eligibility_tool,
    create_support_ticket_tool,
]
