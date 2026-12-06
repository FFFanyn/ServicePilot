import pytest

from customer_support.question_router import QuestionRouter


@pytest.mark.parametrize(
    ("message", "expected_intent", "expected_tool"),
    [
        ("七天无理由退款需要满足什么条件？", "policy_query", "search_policy"),
        ("查询订单 ORD1001，手机号后四位 8821", "order_query", "get_order_status"),
        ("订单 ORD1002 能退款吗？手机号后四位 8821", "refund_eligibility", "check_refund_eligibility"),
        ("查询订单 ORD1001", "fallback", None),
        ("手机号后四位 8821", "fallback", None),
        ("你好", "fallback", None),
        ("", "fallback", None),
    ],
)
def test_route(message, expected_intent, expected_tool):
    decision = QuestionRouter().route(message)

    assert decision.intent == expected_intent
    assert decision.tool_name == expected_tool
    assert decision.reason
