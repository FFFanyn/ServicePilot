"""多意图模型中间件，负责恢复任务、选择规划方式并交给调度器。"""

import json
import logging
import re

from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import HumanMessage

from agents.prompts.planning import PLANNER
from orchestration.aggregator import (
    Answers as Answers,
)
from orchestration.aggregator import (
    Part as Part,
)
from orchestration.aggregator import (
    aggregate as aggregate,
)
from orchestration.aggregator import (
    display_text as display_text,
)
from orchestration.executor import isolate_read_failure as isolate_read_failure
from orchestration.messages import PLAN_KEY, reply, structured
from orchestration.planner import independent_plan
from orchestration.scheduler import dispatch
from orchestration.task_schema import Plan, candidate, fill_pending

logger = logging.getLogger(__name__)


@wrap_model_call
async def multi_intent(request, handler):
    history = request.state.get("messages", [])
    start = next(
        (i for i in reversed(range(len(history))) if isinstance(history[i], HumanMessage)), None
    )
    if start is None:
        return await handler(request)
    text = history[start].text
    pending = history[start - 1].additional_kwargs.get("pending_tasks") if start else None
    supplement = pending and re.search(r"(?:ORD|OL)\d{4,6}|(?<!\d)\d{4}(?!\d)", text, re.I)
    ticket_requested = bool(re.search("人工|工单", text)) or bool(
        supplement and any(t["intent"] == "ticket" for t in pending)
    )
    turn = history[start + 1 :]
    if turn:
        saved = turn[0].additional_kwargs.get(PLAN_KEY)
        if not saved:
            return await handler(request)
        plan = Plan.model_validate(saved)
    else:
        linked_question = re.search(r"另问|还想问|再问|再帮我|还想知道|顺带|除此之外", text)
        # 历史会话可能需要消解省略的订单与指代，避免规则覆盖上下文。
        fast = independent_plan(text) if not start else None
        if not supplement and not linked_question and not fast and not candidate(text):
            return await handler(request)
        context = {
            "当前请求": text,
            "待补充": pending if supplement else [],
            "近期用户输入": [m.text for m in history[:start] if isinstance(m, HumanMessage)][-3:],
        }
        try:
            plan = fill_pending(pending, text) if supplement else fast
            if plan is None:
                plan = await structured(
                    request.model, Plan, PLANNER, json.dumps(context, ensure_ascii=False)
                )
            if re.search("(?<!能)不能退|退不了|无法退款|不符合", text) and any(
                t.intent == "ticket" and t.when != "ineligible" for t in plan.tasks
            ):
                raise ValueError("未正确识别退款条件")
        except Exception as error:
            logger.warning("任务规划失败：%s", type(error).__name__)
            if supplement:
                return reply("请逐笔补充待查订单号和对应的手机号后四位。", pending_tasks=pending)
            return reply("未能可靠拆分请求，请分开提问，每次最多五项。未执行任何操作。")
        if len(plan.tasks) == 1 and not supplement and not linked_question:
            return await handler(request)
    return await dispatch(request, plan, history, turn, ticket_requested)
