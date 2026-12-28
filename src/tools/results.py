from __future__ import annotations

import json
from typing import Any, Literal

# 工具返回结果
ToolOutcome = Literal[
    "success",
    "business_error",
    "partial",
    "insufficient_evidence",
    "unavailable",
    "unknown",
]


def classify_tool_result(content: Any) -> ToolOutcome:
    """
    根据工具返回结果，判断其分类
    """
    # MCP 适配器通常返回单个文本块；多块或非文本结果不作猜测。
    if isinstance(content, list):
        if (
            len(content) != 1
            or not isinstance(content[0], dict)
            or content[0].get("type") != "text"
        ):
            return "unknown"
        content = content[0].get("text")

    if isinstance(content, str):
        try:
            # 尝试转为json
            content = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            # 如果不是json格式，则返回未知
            return "unknown"

    # 如果不是字典类型，返回未知
    if not isinstance(content, dict):
        return "unknown"

    # 如果是字典类型，根据工具返回结果的字段判断其分类
    evidence_status = content.get("evidence_status")
    if evidence_status is not None:
        return (
            {
                "sufficient": "success",
                "partial": "partial",
                "insufficient": "insufficient_evidence",
                "unavailable": "unavailable",
            }.get(evidence_status, "unknown")
            if isinstance(evidence_status, str)
            else "unknown"
        )
    if (
        content.get("error_code") == "LOGISTICS_UNAVAILABLE"
        or content.get("error_code") == "ORDER_SERVICE_UNAVAILABLE"
    ):
        return "unavailable"
    if content.get("ok") is False:
        return "business_error"
    if content.get("ok") is True:
        return "success"

    return "unknown"
