from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ToolPolicy:
    """
    单个工具的执行策略
    """

    operation: Literal["read", "write"]
    timeout_seconds: float
    max_retries: int


# 建立配置
TOOL_POLICIES = {
    "search_policy": ToolPolicy(
        operation="read",
        timeout_seconds=30,
        max_retries=0,
    ),
    "get_order_status": ToolPolicy(
        operation="read",
        timeout_seconds=10,
        max_retries=0,
    ),
    "check_refund_eligibility": ToolPolicy(
        operation="read",
        timeout_seconds=10,
        max_retries=0,
    ),
    "create_support_ticket": ToolPolicy(
        operation="write",
        timeout_seconds=15,
        max_retries=0,
    ),
    "get_logistics_status": ToolPolicy(
        operation="read",
        timeout_seconds=10,
        max_retries=0,
    ),
}
