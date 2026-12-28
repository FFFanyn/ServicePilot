import asyncio

import pytest
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agents.customer_support_agent import build_customer_support_graph
from agents.order_input_guard import user_provided_order_credentials
from customer_support.task_plan import Plan, candidate


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def output(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "internal"}])


def ask(text):
    return {"messages": [HumanMessage(content=text)]}


@pytest.mark.asyncio
async def test_linked_refund_questions_keep_verification_failure_private():
    @tool("check_refund_eligibility")
    def refund(order_id: str, phone_last4: str) -> dict:
        """核验退款。"""
        return {"ok": False, "error": "未找到订单或验证信息不匹配。"}

    @tool("search_policy")
    def policy(query: str) -> dict:
        """查询政策。"""
        return {
            "evidence_status": "sufficient",
            "title": "退款到账时效",
            "source": "policy.md",
            "content": "银行卡通常需要 3 至 7 个工作日。",
            "references": [{}],
        }

    model = Model(
        responses=[
            output(
                "Plan",
                tasks=[
                    dict(
                        id=1,
                        intent="refund",
                        question="能退吗",
                        order_id="ORD1003",
                        phone_last4="0000",
                    ),
                    dict(id=2, intent="policy", question="银行卡退款时效"),
                ],
            )
        ]
    )
    graph = build_customer_support_graph(model, tools=[refund, policy])
    result = await graph.ainvoke(ask("查 ORD1003 尾号0000 的退款资格，另问银行卡退款时效。"))
    answer = result["messages"][-1].text
    assert "不匹配" in answer and "0000" not in answer and "3 至 7" in answer


def test_validation():
    assert candidate("发票怎么开，保修多久")
    assert candidate("ORD1001 和 ORD1002 到哪了")
    assert not candidate("发票怎么开？")
    for deps in ([1], [9]):
        with pytest.raises(ValueError):
            Plan(tasks=[dict(id=1, intent="policy", question="退货", depends_on=deps)])
    messages = ask("ORD1001 尾号1234，ORD1002 尾号5678")["messages"]
    assert user_provided_order_credentials(messages, "ORD1002", "5678")
    assert not user_provided_order_credentials(messages, "ORD1002", "1234")


@pytest.mark.asyncio
async def test_parallel_reads_and_isolation():
    started = set()
    ready = asyncio.Event()

    @tool("search_policy")
    async def search(query: str) -> dict:
        """检索。"""
        started.add(query)
        if len(started) == 2:
            ready.set()
        await asyncio.wait_for(ready.wait(), 2)
        if query == "发票":
            raise RuntimeError("内部异常")
        return {"evidence_status": "sufficient", "text": "保修一年"}

    model = Model(
        responses=[
            output(
                "Plan",
                tasks=[
                    dict(id=1, intent="policy", question="发票"),
                    dict(id=2, intent="policy", question="保修"),
                ],
            ),
            output("Answers", parts=[dict(id=2, answer="保修一年")]),
        ]
    )
    graph = build_customer_support_graph(model, tools=[search])
    result = await graph.ainvoke(ask("分别说下发票怎么开？保修多久？"))
    messages = result["messages"]
    assert started == {"发票", "保修"}
    assert [m.status for m in messages if isinstance(m, ToolMessage)] == ["error", "success"]
    assert "未成功" in messages[-1].text and "保修一年" in messages[-1].text


@pytest.mark.asyncio
async def test_resume_only_pending():
    calls = []

    @tool("search_policy")
    def search(query: str) -> dict:
        """检索。"""
        calls.append(query)
        return {"evidence_status": "sufficient"}

    @tool("get_order_status")
    def order(order_id: str, phone_last4: str) -> dict:
        """查单。"""
        calls.append(order_id)
        return {"ok": True, "status": "已签收"}

    # 两个明确问题由规则拆分，只有缺少原文的模拟政策工具需要模型汇总。
    model = Model(responses=[output("Answers", parts=[dict(id=1, answer="可以开票")])])
    graph = build_customer_support_graph(model, tools=[search, order])
    graph.checkpointer = MemorySaver()
    config = {"configurable": {"thread_id": "follow-up"}}
    first = await graph.ainvoke(ask("发票怎么开？另外查订单"), config)
    assert "请补充" in first["messages"][-1].text
    assert "可以开票" in first["messages"][-1].text
    second = await graph.ainvoke(ask("ORD1001 尾号1234"), config)
    assert "已签收" in second["messages"][-1].text
    assert calls == ["发票怎么开", "ORD1001"]


def test_display_safe_fields():
    from agents.multi_intent import display_text

    text = display_text(
        "ORD8821 尾号8821 手机13812345678 eligible=true item_condition 未拆封 delivered_days_ago",
        {"8821"},
    )
    assert text.count("8821") == 1 and "ORD8821" in text
    assert "13812345678" not in text and "未拆封" in text
    assert not any(
        key in text for key in ("eligible", "true", "item_condition", "delivered_days_ago")
    )


def test_fill_only_pending_orders():
    from customer_support.task_plan import fill_pending

    tasks = [
        dict(id=i, intent="order", question="查订单", order_id=f"ORD100{i}", phone_last4="")
        for i in (1, 2)
    ]
    with pytest.raises(ValueError):
        fill_pending(tasks, "尾号1234")
    assert fill_pending(tasks, "ORD1001 尾号1234，另外查发票") is None
    plan = fill_pending(tasks, "订单号是 ORD1001，手机号后四位1234")
    assert [t.phone_last4 for t in plan.tasks] == ["1234", ""]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "decision", [{"ok": False}, {"ok": True, "eligible": True}, {"ok": True, "eligible": False}]
)
async def test_conditional_approval(decision):
    writes = []

    @tool("check_refund_eligibility")
    def refund(order_id: str, phone_last4: str) -> dict:
        """判断。"""
        return decision

    @tool("create_support_ticket")
    def ticket(order_id: str, phone_last4: str, category: str, summary: str) -> dict:
        """工单。"""
        writes.append(order_id)
        return {"ok": True}

    args = dict(order_id="ORD1001", phone_last4="1234")
    model = Model(
        responses=[
            output(
                "Plan",
                tasks=[
                    dict(id=1, intent="refund", question="能退吗", **args),
                    dict(
                        id=2,
                        intent="ticket",
                        question="转人工",
                        depends_on=[1],
                        when="ineligible",
                        **args,
                    ),
                ],
            ),
            output("Answers", parts=[dict(id=1, answer="退款结果")]),
        ]
    )
    graph = build_customer_support_graph(model, tools=[refund, ticket])
    graph.checkpointer = MemorySaver()
    config = {"configurable": {"thread_id": "conditional"}}
    result = await graph.ainvoke(ask("ORD1001 尾号1234能退吗？如果不能退就转人工"), config)
    assert not writes
    if decision.get("eligible") is False:
        assert result["__interrupt__"]
        await graph.ainvoke(Command(resume={"decisions": [{"type": "approve"}]}), config)
        assert writes == ["ORD1001"]
    else:
        assert not result.get("__interrupt__")
        assert "未执行" in result["messages"][-1].text
        assert "2. 人工客服处理（ORD1001）" in result["messages"][-1].text


@pytest.mark.asyncio
async def test_five_queries_batched_and_missing_answer_visible():
    @tool("search_policy")
    def search(query: str) -> dict:
        """检索。"""
        return {"evidence_status": "sufficient", "text": query}

    questions = ["物流", "优惠券", "开票", "保修", "换货"]
    model = Model(
        responses=[
            output(
                "Plan",
                tasks=[dict(id=i, intent="policy", question=q) for i, q in enumerate(questions, 1)],
            ),
            output("Answers", parts=[dict(id=1, answer="物流说明")]),
        ]
    )
    graph = build_customer_support_graph(model, tools=[search])
    result = await graph.ainvoke(ask("分别说明" + "、".join(questions)))
    batches = [len(m.tool_calls) for m in result["messages"] if isinstance(m, AIMessage)]
    assert batches == [4, 1, 0]
    assert result["messages"][-1].text.count("未能生成可靠答复") == 4


@pytest.mark.asyncio
async def test_invalid_plan_never_dispatches():
    model = Model(
        responses=[
            output(
                "Plan",
                tasks=[
                    dict(id=1, intent="policy", question="发票", depends_on=[2]),
                    dict(id=2, intent="policy", question="保修", depends_on=[1]),
                ],
            )
        ]
    )
    graph = build_customer_support_graph(model)
    result = await graph.ainvoke(ask("分别说下发票怎么开？保修多久？"))
    assert "未执行任何操作" in result["messages"][-1].text
    assert not any(isinstance(m, ToolMessage) for m in result["messages"])
