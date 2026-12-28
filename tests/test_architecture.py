"""旧入口和新模块必须共享同一份运行状态。"""

from importlib import import_module

import pytest

from domain.refund.rules import evaluate_refund


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("service.service", "api.app"),
        ("agents.customer_support_agent", "agents.customer_agent"),
        ("agents.multi_intent", "orchestration.controller"),
        ("customer_support.task_plan", "orchestration.task_schema"),
        ("customer_support.tools", "tools"),
        ("customer_support.store", "infrastructure.repositories.orders"),
        ("customer_support.conversation_memory", "memory.long_term"),
        ("customer_support.trace_service", "observability.tracing"),
        ("rag.rerank", "rag.reranking.rerank"),
    ],
)
def test_legacy_module_identity(old, new):
    assert import_module(old) is import_module(new)


@pytest.mark.parametrize("source", ["demo", "mysql", "snapshot"])
@pytest.mark.parametrize("days", [None, 7, 8])
def test_refund_contract_at_deadline(source, days):
    order = {"ok": True, "status": "已签收", "delivered_days_ago": days}
    if source != "snapshot":
        order["item_condition"] = "未拆封"
    result = evaluate_refund(order, source=source)
    manual = source == "snapshot" and days == 7
    assert result["eligible"] is (None if manual else days == 7)
    if source == "demo":
        assert "requires_manual_review" not in result
    else:
        assert result["requires_manual_review"] is manual
