"""统一退款判定，保留不同数据源的响应约定。"""

from typing import Any, Literal


def evaluate_refund(
    order: dict[str, Any], *, source: Literal["demo", "mysql", "snapshot"], olist: bool = False
) -> dict[str, Any]:
    if not order["ok"]:
        return order
    demo = source == "demo"
    eligible: bool | None = False
    if order["status"] != "已签收":
        reason = (
            "订单尚未签收，请先处理物流问题，暂不能发起退货退款。"
            if demo
            else "订单尚未签收，不满足签收后七天退款判断条件。"
        )
    elif order["delivered_days_ago"] is None or order["delivered_days_ago"] > 7:
        reason = {
            "demo": "订单已超过签收后 7 天的无理由退货期限。",
            "mysql": "订单已超过签收后七天的退款时限。",
            "snapshot": "以数据集快照日计算，订单已超过签收后七天。",
        }[source]
    elif olist or source == "snapshot":
        eligible = None
        label = "Olist" if source == "snapshot" else " Olist "
        reason = f"订单在七天时间窗口内，但{label}原始数据没有商品是否拆封字段，需要人工审核商品状态后才能确定。"
    elif order["item_condition"] != "未拆封":
        reason = "商品已拆封或影响二次销售，不符合演示退款规则。"
    else:
        eligible = True
        reason = (
            "订单在签收后 7 天内且商品未拆封，符合演示退款规则。"
            if demo
            else "订单在签收后七天内且商品未拆封，符合演示退款规则。"
        )
    result = {"ok": True, "eligible": eligible}
    if not demo:
        result["requires_manual_review"] = eligible is None
    return {**result, "reason": reason, "order": order}
