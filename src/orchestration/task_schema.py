"""多意图计划的输入约束、依赖校验和业务条件。"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from orchestration.dependency_graph import (
    dependency_status as dependency_status,
)
from orchestration.dependency_graph import (
    payload as payload,
)
from orchestration.dependency_graph import (
    validate_dependencies,
)

TOOLS = {
    "policy": "search_policy",
    "order": "get_order_status",
    "logistics": "get_logistics_status",
    "refund": "check_refund_eligibility",
    "ticket": "create_support_ticket",
}


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=1, le=5)
    intent: Literal["policy", "order", "logistics", "refund", "ticket", "other"]
    question: str = Field(min_length=1, max_length=500)
    order_id: str = ""
    phone_last4: str = ""
    depends_on: list[int] = Field(default_factory=list)
    when: Literal["success", "delivered", "ineligible", "eligible"] = "success"

    def arguments(self):
        if self.intent == "policy":
            return {"query": self.question}
        args = {"order_id": self.order_id, "phone_last4": self.phone_last4}
        if self.intent == "ticket":
            args.update(category="人工服务", summary=self.question)
        return args


class Plan(BaseModel):
    """按原问题出现顺序列出任务，依赖指向任务编号。"""

    tasks: list[Task] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def check_graph(self):
        validate_dependencies(self.tasks)
        return self


def fill_pending(pending: list[dict], text: str) -> Plan | None:
    """仅接受纯凭据回复。无法唯一绑定时保留待办，不将同一凭据广播到不同订单。"""
    orders = re.findall(r"(?:ORD|OL)\d{4,6}(?!\d)", text.upper())
    rest = re.sub(r"(?:ORD|OL)\d{4,6}(?!\d)", "", text.upper())
    phones = re.findall(r"(?<!\d)[0-9]{4}(?!\d)", rest)
    if not orders and not phones:
        return None
    if re.sub(
        r"订单编号|订单号?|我的|手机|号码|号|尾号|后四位|后4位|是|为|[0-9]{4}|[\s，,。.!！:：]",
        "",
        rest,
    ):
        return None
    known = {t["order_id"].upper() for t in pending if t["order_id"]}
    if len(orders) > 1 or len(phones) > 1 or (not orders and len(known) > 1):
        raise ValueError("无法唯一确定订单")
    order = orders[0] if orders else next(iter(known), "")
    if known and order not in known:
        raise ValueError("订单与待办不一致")
    tasks = []
    for t in pending:
        if t["order_id"].upper() == order or (not t["order_id"] and len(known) <= 1):
            t = {**t, "order_id": order, "phone_last4": phones[0] if phones else t["phone_last4"]}
        tasks.append(t)
    return Plan(tasks=tasks)


def candidate(text: str) -> bool:
    text = text.replace("物流工单", "工单")
    topics = (
        "物流|快递|到哪|发货",
        "退款|退货|能退",
        "发票|开票",
        "保修|质保|维修",
        "人工|工单|投诉",
        "订单状态|查.{0,3}订单(?![^，。？！；]*物流)",
        "优惠|折扣",
        "地址",
        "换货|补发",
        "支付|扣款",
        "隐私|账号",
    )
    return (
        sum(bool(re.search(pattern, text)) for pattern in topics) >= 2
        or len(re.findall(r"(?:ord|ol)\d{4,6}", text, re.I)) > 1
        or bool(re.search(r"另外|同时|分别|顺便|以及|还有|如果|并且|[？?；;]\s*\S", text))
        or len(re.findall(r"怎么|如何|多久|多少|哪里|能否|能不能|是否", text)) >= 2
    )
