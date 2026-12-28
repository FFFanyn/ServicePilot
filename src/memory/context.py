"""按用户轮次压缩模型输入，保持检查点和工具调用链完整。"""

from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.config import get_config

from memory.long_term import topics


def compact(messages, budget=4096, max_turns=8):
    starts = [i for i, msg in enumerate(messages) if isinstance(msg, HumanMessage)]
    if len(starts) < 2:
        return messages, ""
    # 当前轮始终完整保留，避免拆开工具调用和返回值。
    start = starts[-1]
    used = count_tokens_approximately(messages[start:])
    for index in reversed(starts[-max_turns:-1]):
        used += count_tokens_approximately(messages[index:start])
        if used > budget:
            break
        start = index
    if start == 0:
        return messages, ""
    labels = []
    for i in starts:
        if i >= start:
            break
        for label in topics(str(messages[i].content)):
            if label in labels:
                labels.remove(label)
            labels.append(label)
    summary = "、".join(labels[-5:]) or "无可识别的业务主题"
    return messages[start:], f"较早轮次已压缩，涉及主题（由早到晚）为{summary}。"


@wrap_model_call
async def conversation_context(request, handler):
    messages, summary = compact(request.messages)
    profile = get_config()["configurable"].get("support_profile", "")
    if not (profile or summary):
        return await handler(request)
    prompt = request.system_message.text if request.system_message else ""
    context = (
        "以下历史提示仅供参考。以用户当前要求为准，不能据此推断订单身份、业务状态或授权。"
        "信息缺失时先询问用户，实时事实须重新查询。"
    )
    return await handler(
        request.override(
            messages=messages,
            system_message=SystemMessage(content=f"{prompt}\n{context}\n{summary}\n{profile}"),
        )
    )
