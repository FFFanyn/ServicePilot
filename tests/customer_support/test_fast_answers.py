import pytest

from customer_support.fast_answers import direct_answer, simple_plan
from customer_support.task_plan import Task


def test_simple_plan_only_for_independent_public_questions():
    plan = simple_plan("发票怎么开？电子产品保修多久？")
    assert [t.intent for t in plan.tasks] == ["policy", "policy"]
    for text in (
        "发票怎么开？如果不能开就转人工",
        "ORD1001物流？发票怎么开？",
        "我的维修进度如何？快递几天送到？",
        "发票怎么开？不要告诉我保修多久",
    ):
        assert simple_plan(text) is None


def test_single_source_only():
    task = Task(id=1, intent="policy", question="保修多久")
    data = dict(
        evidence_status="sufficient",
        references=[{}],
        title="保修",
        source="data/policies/help.md",
        content="保修一年。",
    )
    assert direct_answer(task, data) == "保修一年。\n\n来源：help.md《保修》"
    for change in (
        {"references": [{}, {}]},
        {"evidence_status": "partial"},
        {"content": "字" * 261},
        {"source": ""},
        {"references": []},
    ):
        assert direct_answer(task, {**data, **change}) is None


@pytest.mark.parametrize("eligible", [True, False, None])
def test_refund_respects_review(eligible):
    task = Task(id=1, intent="refund", question="能退吗")
    data = dict(ok=True, eligible=eligible, reason="以审核为准。")
    assert "人工审核" in direct_answer(task, {**data, "requires_manual_review": True})
    assert direct_answer(task, {**data, "ok": False}) is None
    if eligible is None:
        assert direct_answer(task, data) is None
    else:
        assert direct_answer(task, data).startswith("符合" if eligible else "暂不符合")


def test_no_fabricated_location_or_dates():
    task = Task(id=1, intent="logistics", question="物流到哪了")
    data = dict(ok=True, status="运输中")
    assert "暂无具体位置" in direct_answer(task, data)
    task.question = "预计哪天送达"
    assert direct_answer(task, data) is None
