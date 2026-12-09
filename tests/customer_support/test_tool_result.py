import pytest

from customer_support.tool_result import classify_tool_result


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (
            {"ok": True, "order_id": "ORD1001"},
            "success",
        ),
        (
            {
                "ok": False,
                "error_code": "ORDER_NOT_FOUND_OR_VERIFICATION_FAILED",
            },
            "business_error",
        ),
        (
            {"evidence_status": "unavailable"},
            "unavailable",
        ),
        ({"evidence_status": "sufficient"}, "success"),
        ({"evidence_status": "partial"}, "partial"),
        ({"evidence_status": "insufficient"}, "insufficient_evidence"),
        ({"evidence_status": "unknown", "ok": True}, "unknown"),
        ({"evidence_status": []}, "unknown"),
        ({"ok": False, "error_code": "LOGISTICS_UNAVAILABLE"}, "unavailable"),
        ({"ok": False, "error_code": "ORDER_SERVICE_UNAVAILABLE"}, "unavailable"),
        ([{"type": "text", "text": '{"ok": false}'}], "business_error"),
        ([{"type": "text", "text": '{"ok": true}'}], "success"),
        ([{"type": "text", "text": '{"ok": true}'}, {"type": "text", "text": '{"ok": false}'}], "unknown"),
        (
            '{"ok": true}',
            "success",
        ),
        (
            '{"ok": false}',
            "business_error",
        ),
        (
            "不是 JSON 的普通文本",
            "unknown",
        ),
        (
            {"title": "退款政策"},
            "unknown",
        ),
        (
            None,
            "unknown",
        ),
    ],
)
def test_classify_tool_result(content, expected):
    assert classify_tool_result(content) == expected
