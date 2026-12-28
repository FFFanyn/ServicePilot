"""覆盖政策与实例的最小对照、凭据绑定和安全回退。"""

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from agents.customer_support_agent import build_customer_support_graph
from customer_support.intent_planner import independent_plan


@pytest.mark.parametrize(
    "text, intents",
    [
        ("普通快递一般几天送达？电子产品保修多久？", ["policy", "policy"]),
        ("我的快递到哪了？电子产品保修多久？", ["logistics", "policy"]),
        ("维修初检时间和保修期", ["policy", "policy"]),
        ("发票申请期限、快递普通时效、维修初检时间和保修期", ["policy"] * 4),
        ("查订单状态，另外银行卡退款时效？", ["order", "policy"]),
        ("能不能退款？第三方支付退款时效？", ["refund", "policy"]),
        ("查物流和退款资格。", ["logistics", "refund"]),
    ],
)
def test_semantic_pairs(text, intents):
    plan = independent_plan(text)
    assert [t.intent for t in plan.tasks] == intents
    assert all(not t.order_id and not t.phone_last4 for t in plan.tasks)


@pytest.mark.parametrize(
    "text",
    [
        "查订单状态，如果签收再查退款资格",
        "查物流，不要查退款资格",
        "我说错了，查物流和退款资格",
        "查物流，帮我转人工",
        "帮我查物流，另外今天会下雨吗？",
        "我这单预计哪天到，保修期多久？",
        "ORD4321和ORD6543尾号1234，分别查物流",
        "ORD4321尾号2345，ORD4321尾号9999，分别查物流",
        "开票期限、保修期限、维修初检、快递普通时效、银行卡退款时效、优惠券多久返还",
        "查一下我的维修进度？配送一般要几天？",
    ],
)
def test_uncertain_or_unsafe_routes_fall_back(text):
    assert independent_plan(text) is None


def test_credential_isolation():
    plan = independent_plan("ORD4444 尾号6789 的物流，维修初检时间？")
    lookup, policy = plan.tasks
    assert lookup.arguments() == {"order_id": "ORD4444", "phone_last4": "6789"}
    assert policy.intent == "policy" and not policy.order_id and not policy.phone_last4
    assert "4444" not in policy.question and "6789" not in policy.question
    batch = independent_plan("ORD4321尾号0001，ORD6543尾号0002，分别查物流")
    assert [(t.order_id, t.phone_last4) for t in batch.tasks] == [
        ("ORD4321", "0001"),
        ("ORD6543", "0002"),
    ]


@pytest.mark.asyncio
async def test_no_model_for_clear_order_pair():
    class NoModel(FakeMessagesListChatModel):
        def bind_tools(self, *a, **kw):
            raise AssertionError("不应调用大模型")

    @tool("get_order_status")
    def order(order_id: str, phone_last4: str) -> dict:
        """查询状态。"""
        return {"ok": True, "status": "运输中"}

    @tool("check_refund_eligibility")
    def refund(order_id: str, phone_last4: str) -> dict:
        """判断资格。"""
        return {"ok": True, "eligible": False, "reason": "尚未签收。"}

    graph = build_customer_support_graph(NoModel(responses=[]), tools=[order, refund])
    state = await graph.ainvoke(
        {"messages": [HumanMessage(content="ORD3456 尾号7890，查物流，还能退款吗？")]}
    )
    answer = state["messages"][-1].text
    assert "运输中" in answer and "尚未签收" in answer and "7890" not in answer
