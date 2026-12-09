"""只读物流 MCP 服务，通过现有订单校验读取演示数据。"""

from pathlib import Path
import logging
import sys

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
if __name__ == "__main__":
    load_dotenv(ROOT / ".env", override=False)

from customer_support.store import get_order_status  # noqa: E402

server = FastMCP("ecommerce-logistics")
logger = logging.getLogger(__name__)


@server.tool()
def get_logistics_status(order_id: str, phone_last4: str) -> dict:
    """校验订单号及手机号后四位后，查询订单物流状态和延迟。"""
    try:
        result = get_order_status(order_id, phone_last4)
    except Exception as error:
        logger.warning("物流查询不可用：error_type=%s", type(error).__name__)
        return {"ok": False, "error": "物流查询暂不可用，请稍后重试。",
                "error_code": "LOGISTICS_UNAVAILABLE"}
    if not result.get("ok"):
        return {"ok": False, "error": "未找到订单或验证信息不匹配。",
                "error_code": "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED"}
    return {key: result[key] for key in (
        "ok", "order_id", "status", "is_delivery_late", "delivery_delay_days",
        "delivered_at", "estimated_delivery_at",
    ) if key in result}


if __name__ == "__main__":
    server.run(transport="stdio")
