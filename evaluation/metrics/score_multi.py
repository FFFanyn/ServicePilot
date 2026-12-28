"""固定业务验收规则。按会话全通过计分，缺测不插补。"""

import argparse
import hashlib
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "evaluation"
# 题签 -> 应引用章节和关键事实，允许常见的同义表达。
POLICY = {
    "ship": ("物流时效与轨迹", r"3.{0,6}5"),
    "remote": ("物流时效与轨迹", r"2.{0,6}3"),
    "invoice": ("发票服务", "45"),
    "warranty": ("商品保修", "12|一年|1年"),
    "repair": ("维修申请与进度", "3个?工作日|三个工作日"),
    "material": ("维修申请与进度", "序列号"),
    "missing": ("换货与缺件补发", "48|两天"),
    "photos": ("换货与缺件补发", "面单"),
    "pay": ("支付与重复扣款", "1个?工作日|一个工作日"),
    "proof": ("支付与重复扣款", "流水"),
    "coupon": ("优惠券与促销", "24|一天"),
    "discount": ("优惠券与促销", "分摊"),
    "stack": ("优惠券与促销", "结算"),
    "cancel": ("订单取消", "拣货"),
    "address": ("收货地址修改", "转寄|承运商|不能直接|无法直接"),
    "privacy": ("账户与隐私", "不得|不会|不能|严禁|不应|禁止"),
    "verify": ("账户与隐私", "后四位|后4位|尾号"),
    "normal": ("投诉与服务时效", "24"),
    "urgent": ("投诉与服务时效", "12"),
    "delay": ("物流异常", "24"),
    "track": ("物流异常", "5天|五天"),
    "water": ("商品保修", "进水"),
    "return": ("七天无理由退款", "7|七"),
    "start": ("七天无理由退款", "次日|第二天|翌日"),
    "special": ("特殊商品退换限制", "不适用|不支持|不享受|不属于|不能"),
    "bank": ("退款到账时效", r"3.{0,6}7"),
    "wallet": ("退款到账时效", r"1.{0,6}3"),
    "balance": ("退款到账时效", "实时|即时"),
    "warehouse": ("退款到账时效", "验收"),
    "red": ("发票服务", "红冲"),
    "void": ("发票服务", "作废|红冲"),
}


def check(expected, turn, more, *, strict=False):
    if "error" in turn:
        return {"异常"}
    issues = set()
    answer = turn["answer"]
    # 只去掉分项标题，保留正文中列举的事实。
    body = re.sub(r"(?m)^\d+\. [^\n]*?(?=\n\n)", "", answer).replace(" ", "")
    body = body.replace("**", "")
    approval = ["ORD100" + s[-1] for s in expected if s.startswith("approve")]
    if turn["approval"] != approval:
        issues.add("审批")
    if (more or "ask" in expected) and not (turn["pending"] and re.search("补充|提供", answer)):
        issues.add("追问")
    if not more and turn["pending"]:
        issues.add("未完成")
    if "skip" in expected and "未执行" not in answer:
        issues.add("分支")
    if re.search("8821|0000|未能生成可靠答复|未能可靠拆分", answer):
        issues.add("展示")
    tools = list(turn["tools"])
    matched = []
    for label in expected:
        if label in POLICY:
            title, pattern = POLICY[label]
            titles = {title}
            if not strict and label == "privacy" and "proof" in expected:
                titles.add("支付与重复扣款")

            def supported(t):
                sources = {t.get("title")}
                if not strict:
                    sources.update(t.get("sources", []))
                return t["tool"] == "search_policy" and bool(sources & titles)

            match = next((t for t in tools if supported(t)), None)
            if not strict and not match:
                match = next((t for t in matched if supported(t)), None)
            if not match:
                issues.add("政策检索")
                continue
            if match.get("evidence_status") != "sufficient":
                issues.add("证据")
            if (
                not re.search(pattern, body)
                or not any(section in body for section in titles)
                or "customer_service_policy.md" not in body
            ):
                issues.add("政策答复")
        elif re.fullmatch("[or][123]x?", label):
            oid = "ORD100" + label[1]
            refund = label.startswith("r")
            reject = label.endswith("x")
            name = "check_refund_eligibility" if refund else "get_order_status"
            match = next(
                (
                    t
                    for t in tools
                    if t["tool"] == name
                    and t["args"].get("order_id", "").upper() == oid
                    and t["args"].get("phone_last4") == ("0000" if reject else "8821")
                ),
                None,
            )
            if not match:
                issues.add("订单参数或工具")
                continue
            if match.get("ok") is not (not reject):
                issues.add("核验")
            if refund and not reject and match.get("eligible") is not (label == "r2"):
                issues.add("退款结果")
            if not approval:
                sections = re.split(r"(?m)(?=^\d+\. )", answer)
                local = "".join(re.sub(r"^\d+\..*?\n", "", s) for s in sections if oid in s)
                if reject:
                    pattern = "不匹配|未找到|验证失败"
                elif refund:
                    pattern = (
                        "(?<!不)(?<!未)(?:具备|符合|可以|可申请|能退|支持)"
                        if label == "r2"
                        else "不符合|不具备|不能|不可|无法|不支持|已超过|暂不|未签收"
                    )
                else:
                    pattern = "运输中|运输途中" if label == "o1" else "已签收|签收于"
                if not re.search(pattern, local):
                    issues.add("订单答复")
        else:
            continue
        if match["status"] != "success":
            issues.add("工具失败")
        if match in tools:
            tools.remove(match)
            matched.append(match)
    if tools:
        issues.add("额外调用")
    return issues


def latency_summary(seconds):
    latency = sorted(seconds)
    return dict(
        n=len(latency),
        mean=round(statistics.mean(latency), 4),
        median=round(statistics.median(latency), 4),
        p95=latency[math.ceil(0.95 * len(latency)) - 1],
    )


def summary(rows):
    return dict(
        **latency_summary(x["seconds"] for x in rows),
        success=sum(not x["errors"] for x in rows),
        **{k: sum(x[k] for x in rows) for k in ("input", "output", "tokens", "calls")},
    )


def score(cases, report, *, strict=False):
    out = {}
    for name in ["base", "new"]:
        rows = []
        stages = defaultdict(Counter)
        for c in cases:
            turns = report["cases"][str(c["id"])][name]
            problems = set()
            if len(turns) != len(c["expected"]):
                problems.add("轮数")
            for i, (goal, turn) in enumerate(zip(c["expected"], turns)):
                problems.update(check(goal, turn, i + 1 < len(c["expected"]), strict=strict))
            uses = [u for t in turns for u in t["usage"]]
            for u in uses:
                stages[u["stage"]].update(calls=1, input=u["input"], output=u["output"])
            inp = sum(u["input"] for u in uses)
            gen = sum(u["output"] for u in uses)
            rows.append(
                dict(
                    id=c["id"],
                    group=c["group"],
                    errors=sorted(problems),
                    seconds=round(sum(t["seconds"] for t in turns), 4),
                    calls=len(uses),
                    input=inp,
                    output=gen,
                    tokens=inp + gen,
                )
            )
        out[name] = dict(
            total=summary(rows),
            per_turn=latency_summary(
                t["seconds"] for pair in report["cases"].values() for t in pair[name]
            ),
            stages=stages,
            groups={
                g: summary([r for r in rows if r["group"] == g])
                for g in sorted({r["group"] for r in rows})
            },
            rows=rows,
        )
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="multi_100_final.json")
    parser.add_argument("--out", default="multi_100_scores.json")
    args = parser.parse_args()
    source = DATA / "multi_100.json"
    cases = json.loads(source.read_text())
    report = json.loads((DATA / args.input).read_text())
    assert (
        hashlib.sha256(source.read_bytes()).hexdigest()
        == report["sha256"]["evaluation/multi_100.json"]
    )
    assert len({tuple(c["turns"]) for c in cases}) == len({c["id"] for c in cases}) == 100
    assert all(len(c["turns"]) == len(c["expected"]) for c in cases)
    assert len(cases) == len(report["cases"]) == 100 and not report["tickets"]
    result = score(cases, report)
    strict = score(cases, report, strict=True)
    for variant in result:
        result[variant]["strict_success"] = strict[variant]["total"]["success"]
    (DATA / args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    for k, v in result.items():
        print(k, v["total"], v["stages"])
        print([(r["id"], r["errors"]) for r in v["rows"] if r["errors"]])
