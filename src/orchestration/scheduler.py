"""按依赖分批分发，只读任务最多四个并发，写任务单独审批。"""

from uuid import uuid4

from langchain_core.messages import ToolMessage

from orchestration.aggregator import aggregate, display_text
from orchestration.dependency_graph import dependency_status, payload
from orchestration.messages import PLAN_KEY, PREFIX, reply, user_provided_order_credentials
from orchestration.task_schema import TOOLS


async def dispatch(request, plan, history, turn, ticket_requested):
    names = {tool.name for tool in request.tools}
    results = {
        int(m.tool_call_id.split("_")[-1]): m
        for m in turn
        if isinstance(m, ToolMessage) and m.tool_call_id.startswith(PREFIX)
    }
    notes = {
        key: "工具执行未成功，请核实后重试。" for key, m in results.items() if m.status == "error"
    }
    for key, message in results.items():
        data = payload(message)
        if data.get("ok") is False:
            notes[key] = data.get("error") or "业务查询未成功，请核实后重试。"
        elif data.get("evidence_status") in ("insufficient", "unavailable"):
            notes[key] = data.get("content") or "当前证据不足，无法确定。"
    pending = []
    calls = []
    remaining = [t for t in plan.tasks if t.id not in results]
    # 先处理只读任务。工单独占一个批次，由原有 HITL 中间件中断并恢复。
    remaining.sort(key=lambda t: t.intent == "ticket")
    while remaining:
        before = len(remaining)
        for task in remaining.copy():
            if not all(p in results or p in notes for p in task.depends_on):
                continue
            if task.intent == "ticket" and (calls or len(remaining) > 1):
                continue
            remaining.remove(task)
            name = TOOLS.get(task.intent)
            if task.intent == "logistics" and name not in names:
                name = TOOLS["order"]
            if any(p in notes for p in task.depends_on):
                notes[task.id] = "前置任务未完成，未执行。"
                if any(p in pending for p in task.depends_on):
                    pending.append(task.id)
                continue
            reason = dependency_status(task, results)
            if reason:
                notes[task.id] = reason
            elif name not in names:
                notes[task.id] = "暂时无法处理此问题，请单独说明需求。"
            elif task.intent == "ticket" and not ticket_requested:
                notes[task.id] = "未提交工单，如需人工处理请明确说明。"
            elif task.intent != "policy" and not user_provided_order_credentials(
                history, task.order_id, task.phone_last4
            ):
                notes[task.id] = "请补充对应订单号和手机号后四位。"
                pending.append(task.id)
            else:
                args = task.arguments()
                if task.intent == "ticket":
                    args["summary"] = display_text(task.question, {task.phone_last4})
                calls.append(
                    {
                        "name": name,
                        "args": args,
                        "id": f"{PREFIX}{uuid4().hex[:20]}_{task.id}",
                    }
                )
                if len(calls) == 4:
                    break
        if calls or before == len(remaining):
            break
    if calls:
        return reply(calls=calls, **{PLAN_KEY: plan.model_dump()})
    waiting = [t.model_dump() for t in plan.tasks if t.id in pending]
    for task in waiting:
        task["depends_on"] = [p for p in task["depends_on"] if p in pending]
        if not task["depends_on"]:
            task["when"] = "success"
    return await aggregate(request.model, plan, results, notes, waiting)
