"""识别无依赖的只读请求。只要一个分句不明确，整句退回模型规划。"""

import re

from orchestration.task_schema import Plan, Task

ORDER = re.compile(r"(?<![a-z0-9])(?:ORD|OL)[0-9]{4,6}(?![a-z0-9])", re.I)
PHONE = re.compile(
    r"(?:手机(?:号)?(?:后四位|后4位|尾号)?|尾号|后四位|后4位)[是为:： ]*([0-9]{4})(?!\d)"
)
# 含条件、否定、跨句指代、写入或纠正的请求不能拆成并发读取。
COMPLEX = re.compile(
    r"如果|假如|若|否则|除非|只要|才查|前提|一旦|先查|然后|接着|再决定|再判断|就转|则|"
    r"不要|不用|无需|不必|(?<!分)别查|不查|不是|说错|改成|更正|取消申请|不想|只查|"
    r"它|那个|上面|上次|上一|刚才|前者|后者|第二个|该订单|这笔|那笔|"
    r"人工|真人|转接|创建|帮我退|申请退款|提交工单|投诉处理|催单|分别说|分别说明"
)
SPLIT = re.compile(
    r"(?:[，,。；;?？、！!]+|另外|另问|顺便|同时|还有|还想问|以及|还想知道|再查|再问|和|与|及)"
)
# 公共问题必须有具体的规则、时限或流程信号。仅出现“快递”“退款”不足以触发。
PUBLIC = re.compile(
    r"(?:普通|偏远|一般|通常|标准).{0,8}(?:快递|配送|物流|送达)|"
    r"(?:快递|配送|物流).{0,6}(?:时效|一般|通常|几天送达|多久送达|没轨迹|没有新轨迹|联系承运商)|"
    r"(?:维修|售后).{0,8}(?:初检|材料|凭证)|(?:保修|质保).{0,8}(?:期|时长|多久|几个月|进水|免费)|"
    r"(?:发票|开票|专票).{0,12}(?:期限|多久|多少天|最晚|最迟|怎么|如何|开错|红冲)|"
    r"(?:银行卡|第三方支付|余额|信用卡|退货退款).{0,10}(?:多久|时效|到账|发起)|"
    r"(?:无理由|七天|7天|定制商品).{0,12}(?:退|期限|算起|算|限制)|"
    r"(?:普通|异常|咨询).{0,6}工单.{0,8}(?:时效|多久|回复|响应)|"
    r"(?:缺件|漏发|换货|破损).{0,12}(?:举证|照片|时限|多久)|"
    r"(?:优惠券|满减|活动).{0,12}(?:退回|返还|叠加|扣|分摊)|"
    r"(?:扣款|支付失败).{0,12}(?:恢复|凭证|证据|流水)|"
    r"(?:地址|拣货|出库).{0,12}(?:修改|改地址|取消)|"
    r"(?:客服|核实).{0,12}(?:验证码|密码|订单身份)"
)
PRIVATE = re.compile(
    r"我的|我这|这单|我买|查下|查一下|进度|实际|现在到|到哪|哪天到|到了吗|还没到|是否到账|具体位置|预计哪天"
)
LOOKUPS = (
    ("order", r"(?:我的)?订单(?:现在|当前)?状态(?:如何|怎样|怎么样)?|订单|状态"),
    (
        "logistics",
        r"(?:我的)?(?:订单)?(?:物流|快递|包裹)(?:状态|到哪(?:里)?了?|进度|到哪儿了|是否延迟)?",
    ),
    (
        "refund",
        r"(?:我|这单)?还?(?:能不能|能否|可以|能|可不可以)退(?:货|款)?吗?|(?:是否)?(?:符合)?退款资格|是否能退(?:货|款)?",
    ),
)


def policy_query(text: str) -> str:
    """补足检索主题，不引入答案、订单号或用户凭据。"""
    text = re.sub(r"^(?:请问|先问|先说|再说|说说|解释|告诉我|我想问|给我说说)", "", text)
    text = re.sub(r"(?:分别是什么|也说一下|呢)$", "", text)
    if re.fullmatch(r"(?:换货)?缺件举证时限", text):
        return "收到缺件后，多久内要提交补发所需的照片？"
    if re.fullmatch(r"(?:退款|支付|物流)?异常工单响应时(?:效|间)", text):
        return text + "是多久？"
    if re.fullmatch(r"(?:银行卡|第三方支付|余额|信用卡)退款时效", text):
        return text + "是多久，何时到账？"
    if re.fullmatch(r"(?:投诉时)?普通(?:咨询)?工单(?:多久回复|多久响应|响应时间|时效)", text):
        return "普通咨询工单的目标响应时间是多久？"
    if re.fullmatch(r"(?:说说)?(?:快递普通时效|普通快递(?:配送)?时效)呢?", text):
        return "普通快递预计几天送达？"
    if re.fullmatch(r"(?:问|说说)?维修初检(?:时间|时限|几天|多久)", text):
        return "维修申请后多久完成初检？"
    if re.fullmatch(r"(?:商品|电子产品)?保修期(?:限)?", text):
        return "商品保修期限是多久？"
    if re.fullmatch(r"(?:开票|发票申请)期限", text):
        return "订单完成后多久内可以申请发票？"
    return text


def classify_clause(text: str) -> str | None:
    if re.search(r"并且|并查|又|还要|或者|还是|转给|帮忙办理|给我办理", text):
        return None
    query = re.sub(
        r"^(?:请|麻烦|帮我|我要|我想|我想问|说说|问下|问|看看|告诉我|查询|查一下|查|判断|先说|先问|解释|了解|一下)+",
        "",
        text,
    )
    for intent, pattern in LOOKUPS:
        if re.fullmatch(pattern, query):
            return intent
    if not PRIVATE.search(text) and PUBLIC.search(text):
        return "policy"
    return None


def independent_plan(text: str) -> Plan | None:
    if len(text) > 400 or COMPLEX.search(text):
        return None
    orders = ORDER.findall(text)
    phones = PHONE.findall(text)
    if len(orders) > 1:
        return batch_lookup(text)
    if len(phones) > 1:
        return None
    # 严格限制凭据提取，后续还需通过 order_input_guard 及数据库核验。
    clean = PHONE.sub("", ORDER.sub("", text))
    if re.search(r"\d{4}|手机|尾号|后四位|后4位", clean):
        return None
    tasks = []
    for piece in SPLIT.split(clean):
        clause = re.sub(r"\s+", "", piece).strip("：:")
        if not clause or clause in {"先", "再", "问一下", "我想问"}:
            continue
        if orders and re.fullmatch(
            r"(?:帮我|麻烦|请)?(?:查一下|查询|查)?(?:订单号?|订单编号)?", clause
        ):
            continue
        clause = re.sub(r"^(?:的|查的|查询的|查订单的|订单的|订单号是)", "", clause)
        intent = classify_clause(clause)
        if not intent or len(tasks) >= 5:
            return None
        if intent == "policy":
            task = Task(id=len(tasks) + 1, intent=intent, question=policy_query(clause))
        else:
            task = Task(
                id=len(tasks) + 1,
                intent=intent,
                question=clause,
                order_id=orders[0].upper() if orders else "",
                phone_last4=phones[0] if phones else "",
            )
        tasks.append(task)
    if len(tasks) < 2 or ((orders or phones) and all(t.intent == "policy" for t in tasks)):
        return None
    return Plan(tasks=tasks)


def batch_lookup(text: str) -> Plan | None:
    """仅处理逐笔给出凭据且共用一个明确动作的订单列表。"""
    compact = re.sub(r"\s+", "", text)
    pair = re.compile(r"((?:ORD|OL)[0-9]{4,6})(?:手机(?:号)?后四位|尾号)([0-9]{4})(?!\d)", re.I)
    pairs = pair.findall(compact)
    if not 2 <= len(pairs) <= 5 or len({oid.upper() for oid, _ in pairs}) != len(pairs):
        return None
    shape = pair.sub("#", compact)
    match = re.fullmatch(
        r"#(?:[，,、和与跟]#){1,4}[，,]?(?:都|分别)(?:查一下|查询|查|看|看看|判断)?(物流|订单状态|状态|退款资格|能否退款|能不能退)[。？?]?",
        shape,
    )
    if not match or shape.count("#") != len(pairs):
        return None
    subject = match.group(1)
    intent = classify_clause(subject)
    if intent is None:
        return None
    return Plan(
        tasks=[
            Task(id=i, intent=intent, question=subject, order_id=oid.upper(), phone_last4=phone)
            for i, (oid, phone) in enumerate(pairs, 1)
        ]
    )
