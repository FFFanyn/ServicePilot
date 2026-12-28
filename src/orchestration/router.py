"""使用确定性规则识别明确的客服意图。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

RouteIntent = Literal["policy_query", "order_query", "refund_eligibility", "fallback"]


@dataclass(frozen=True)
class RouteDecision:
    """记录路由意图、选定的工具及规则原因。"""

    intent: RouteIntent
    tool_name: str | None
    reason: str


class QuestionRouter:
    """仅对当前消息中明确的业务意图选择工具。"""

    def route(self, message: str) -> RouteDecision:
        text = re.sub(r"\s+", "", message.lower())
        has_order_id = bool(re.search(r"(?:ord|ol)\d{4,6}", text, re.IGNORECASE))
        has_phone_last4 = bool(re.search(r"(?:手机|手机号|后四位)[^\d]{0,8}\d{4}", text))

        if has_order_id and has_phone_last4:
            if any(term in text for term in ("退款", "退货", "能退", "资格")):
                return RouteDecision(
                    intent="refund_eligibility",
                    tool_name="check_refund_eligibility",
                    reason="包含订单号、手机号后四位和退款资格相关词",
                )
            if any(term in text for term in ("查询", "状态", "物流", "延迟", "到哪")):
                return RouteDecision(
                    intent="order_query",
                    tool_name="get_order_status",
                    reason="包含订单号、手机号后四位和订单查询相关词",
                )

        policy_terms = (
            "政策",
            "规则",
            "条件",
            "七天无理由",
            "发票",
            "保修",
            "质保",
            "换货",
            "补发",
            "取消订单",
            "退款到账",
            "收货地址",
            "修改地址",
            "支付失败",
            "重复扣款",
            "优惠券",
            "促销",
            "隐私",
            "验证码",
            "投诉",
            "维修",
            "人工客服",
            "真人客服",
        )
        if not has_order_id and any(term in text for term in policy_terms):
            return RouteDecision(
                intent="policy_query",
                tool_name="search_policy",
                reason="未识别到订单号，且命中政策类关键词",
            )

        return RouteDecision(
            intent="fallback",
            tool_name=None,
            reason="规则无法明确确定工具，交由大模型处理",
        )
