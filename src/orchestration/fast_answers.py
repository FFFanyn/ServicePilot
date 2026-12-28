"""仅在问题和结果结构明确时短路模型。"""

import re
from pathlib import Path

from orchestration.task_schema import Plan, Task

# 只接受完整匹配的独立政策问句，含指代、条件、写操作或复杂并列时交回规划器。
TOPIC = re.compile(r"保修|发票|退款到账|快递|维修|扣款|优惠券|工单|无理由|补发|签收")
QUESTION = re.compile(r"多久|几天|多少|几个月|如何|怎么|哪些|能否|可以|会不会|能不")
COMPLEX = re.compile(
    r"如果|否则|先|再|之后|这个|那个|它|上述|人工|创建|提交工单|帮我|订单号|尾号|手机号|(?:ord|ol)\d|以及|分别|[，、,]",
    re.I,
)


def simple_plan(text: str) -> Plan | None:
    if (
        len(text) > 250
        or COMPLEX.search(text)
        or re.search("订单|查一下|取消|不要|不必|不用|无需|本人|我的|查物流|退货申请|进度", text)
    ):
        return None
    clauses = [q.strip() for q in re.split(r"[？?；;]", text) if q.strip()]
    if not 2 <= len(clauses) <= 5:
        return None
    if not all(TOPIC.search(q) and QUESTION.search(q) for q in clauses):
        return None
    return Plan(tasks=[Task(id=i, intent="policy", question=q) for i, q in enumerate(clauses, 1)])


def direct_answer(task: Task, data: dict) -> str | None:
    if task.intent == "policy":
        refs = data.get("references")
        if (
            data.get("evidence_status") != "sufficient"
            or not isinstance(refs, list)
            or len(refs) != 1
            or not data.get("title")
            or not data.get("source")
        ):
            return None
        body = data.get("content")
        if not isinstance(body, str) or not body.strip() or len(body) > 260:
            return None
        return f"{body.strip()}\n\n来源：{Path(data['source']).name}《{data['title']}》"
    if data.get("ok") is not True:
        return None
    if task.intent == "refund":
        reason = data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            return None
        if data.get("requires_manual_review"):
            return f"需要人工审核。{reason}"
        if type(data.get("eligible")) is bool:
            return ("符合退款条件。" if data["eligible"] else "暂不符合退款条件。") + reason
    if task.intent in ("order", "logistics") and data.get("status"):
        # 仅回答状态/物流，金额、商品明细等其他请求需要模型解读。
        if re.search(
            r"金额|价格|多少钱|费用|明细|商品|买的|地址|时间|预计|何时|哪天|几号|多久|原因|为什么|单号|快递公司",
            task.question,
        ):
            return None
        product = data.get("product_name")
        if product and not re.search("[一-龥]", str(product)):
            return None
        msg = f"{product or '订单'}当前状态为「{data['status']}」。"
        days = data.get("delivered_days_ago")
        if data["status"] == "已签收" and isinstance(days, int) and days >= 0:
            msg += f"签收距今 {days} 天。"
        if data.get("item_condition") and data["status"] == "已签收":
            msg += f"商品状态为{data['item_condition']}。"
        if data.get("is_delivery_late") is True:
            msg += "物流已延迟。"
            if data.get("delivery_delay_days") is not None:
                msg += f"延迟 {data['delivery_delay_days']} 天。"
        elif data.get("is_delivery_late") is False:
            msg += "物流未延迟。"
        elif re.search("延迟|超时|晚到", task.question):
            msg += "暂无足够信息判断是否延迟。"
        if task.intent == "logistics" and data.get("status") == "运输中":
            msg += "暂无具体位置记录。"
        return msg
    return None
