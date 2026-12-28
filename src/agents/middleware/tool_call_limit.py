"""按服务生成的运行编号限制工具调用；人工恢复视为新的运行。"""

from typing import Annotated

from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.middleware.tool_call_limit import (
    ToolCallLimitExceededError,
    ToolCallLimitState,
)
from langchain.agents.middleware.types import PrivateStateAttr, hook_config
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.channels.untracked_value import UntrackedValue
from typing_extensions import NotRequired


class PerRunLimitState(ToolCallLimitState):
    tool_limit_run_marker: NotRequired[Annotated[str, UntrackedValue, PrivateStateAttr]]


class PerRunToolCallLimit(ToolCallLimitMiddleware):
    state_schema = PerRunLimitState

    @hook_config(can_jump_to=["end"])
    def after_model(self, state, runtime):
        info = runtime.execution_info
        run_id = str(info.run_id) if info and info.run_id else None
        is_new_run = bool(run_id and state.get("tool_limit_run_marker") != run_id)
        current = {**state, "run_tool_call_count": {}} if is_new_run else state
        try:
            update = super().after_model(current, runtime)
        except ToolCallLimitExceededError:
            # 整批中止时，为每个未执行调用补充工具结果，避免破坏后续对话的消息配对。
            last = current["messages"][-1]
            blocked = [
                ToolMessage(
                    content="本次请求工具调用次数已达上限，未执行此调用。",
                    tool_call_id=call["id"],
                    name=call["name"],
                    status="error",
                )
                for call in last.tool_calls
            ]
            blocked.append(
                AIMessage(
                    content="本次请求的工具调用次数已达上限，请缩小问题范围后重试。",
                    additional_kwargs={"tool_call_limit_exceeded": True},
                )
            )
            return {"messages": blocked, "jump_to": "end", "tool_limit_run_marker": run_id}
        if is_new_run:
            return {"run_tool_call_count": {}, **(update or {}), "tool_limit_run_marker": run_id}
        return update


def is_limit_message(message) -> bool:
    return (
        isinstance(message, AIMessage)
        and message.additional_kwargs.get("tool_call_limit_exceeded") is True
    )


def limit_error() -> ToolCallLimitExceededError:
    return ToolCallLimitExceededError(thread_count=0, run_count=6, thread_limit=None, run_limit=5)
