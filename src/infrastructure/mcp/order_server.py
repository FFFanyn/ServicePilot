"""只读订单 MCP 服务：复用既有订单与退款业务逻辑。"""

import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
if __name__ == "__main__":
    load_dotenv(ROOT / ".env", override=False)

from infrastructure.repositories.orders import get_order_status as query_order  # noqa: E402
from infrastructure.repositories.orders import refund_eligibility  # noqa: E402

server = FastMCP("ecommerce-orders")
logger = logging.getLogger(__name__)


def _read_order(operation, order_id: str, phone_last4: str) -> dict:
    try:
        result = operation(order_id, phone_last4)
    except Exception as error:
        logger.warning("订单服务不可用：error_type=%s", type(error).__name__)
        return {
            "ok": False,
            "error": "订单服务暂不可用，请稍后重试。",
            "error_code": "ORDER_SERVICE_UNAVAILABLE",
        }
    if not result.get("ok"):
        return {
            "ok": False,
            "error": "未找到订单或验证信息不匹配。",
            "error_code": "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED",
        }
    return result


@server.tool()
def get_order_status(order_id: str, phone_last4: str) -> dict:
    """验证订单号和手机号后四位，查询订单信息。"""
    return _read_order(query_order, order_id, phone_last4)


@server.tool()
def get_logistics_status(order_id: str, phone_last4: str) -> dict:
    """验证订单号和手机号后四位，查询历史订单物流状态和延迟。"""
    result = _read_order(query_order, order_id, phone_last4)
    if not result.get("ok"):
        return result
    return {
        key: result[key]
        for key in (
            "ok",
            "order_id",
            "status",
            "is_delivery_late",
            "delivery_delay_days",
            "delivered_at",
            "estimated_delivery_at",
        )
        if key in result
    }


@server.tool()
def check_refund_eligibility(order_id: str, phone_last4: str) -> dict:
    """验证订单号和手机号后四位，按已有规则判断退款资格。"""
    return _read_order(refund_eligibility, order_id, phone_last4)


if __name__ == "__main__":
    server.run(transport="stdio")
