"""构造 Agent 调用参数并处理需要恢复的中断。"""

import asyncio
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langfuse.langchain import CallbackHandler
from langgraph.types import Command
from langsmith import uuid7

from agents import DEFAULT_AGENT, AgentGraph
from api.confirmation import (
    TicketDecisionRequired,
    _decide_ticket_interrupt,
    _extract_ticket_interrupt,
    _hitl_resume_value,
)
from core import settings
from memory.long_term import resolve_scope, update_memory
from schema import UserInput


async def _handle_input(
    user_input: UserInput,
    agent: AgentGraph,
    agent_id: str = DEFAULT_AGENT,
    *,
    resolved_thread_id: str | None = None,
) -> tuple[dict[str, Any], UUID]:
    """
    Parse user input and handle any required interrupt resumption.
    Returns kwargs for agent invocation and the run_id.
    """
    run_id = uuid7()
    thread_id = resolved_thread_id or user_input.thread_id or str(uuid4())
    user_id = user_input.user_id or str(uuid4())
    options = dict(user_input.agent_config or {})
    key = options.pop("memory_key", None)
    try:
        thread_id, owner = resolve_scope(thread_id, key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if owner and agent_id != "customer-support":
        raise HTTPException(status_code=422, detail="长期记忆仅适用于客服")
    if owner:
        user_id = owner

    configurable = {"thread_id": thread_id, "user_id": user_id}
    if agent_id == "customer-support":
        configurable["require_ticket_approval"] = True
    if user_input.model is not None:
        configurable["model"] = user_input.model

    callbacks: list[Any] = []
    if settings.LANGFUSE_TRACING:
        # Initialize Langfuse CallbackHandler for Langchain (tracing)
        langfuse_handler = CallbackHandler()

        callbacks.append(langfuse_handler)

    if user_input.agent_config:
        # Check for reserved keys (including 'model' even if not in configurable)
        reserved_keys = {
            "thread_id",
            "user_id",
            "model",
            "confirmed_action_id",
            "approval_token",
            "require_ticket_approval",
        }
        if overlap := reserved_keys & user_input.agent_config.keys():
            raise HTTPException(
                status_code=422,
                detail=f"agent_config contains reserved keys: {overlap}",
            )
        if "support_profile" in options:
            raise HTTPException(status_code=422, detail="禁止覆盖客服记忆")
        configurable.update(options)

    config = RunnableConfig(
        configurable=configurable,
        run_id=run_id,
        callbacks=callbacks,
    )

    # Check for interrupts that need to be resumed
    state = await agent.aget_state(config=config)
    interrupted_tasks = [
        task for task in state.tasks if hasattr(task, "interrupts") and task.interrupts
    ]

    input: Command | dict[str, Any]

    if interrupted_tasks:
        interrupt = interrupted_tasks[0].interrupts[0]

        ticket_interrupt = (
            _extract_ticket_interrupt(interrupt) if agent_id == "customer-support" else None
        )

        if ticket_interrupt is not None:
            # 工单确认必须来自同一个会话，并使用稳定的用户标识。
            if not user_input.thread_id or not user_input.user_id:
                raise HTTPException(
                    status_code=400,
                    detail="确认工单时必须提供 thread_id 和 user_id",
                )

            try:
                decision_result = await _decide_ticket_interrupt(
                    interrupt=interrupt,
                    config=config,
                    message=user_input.message,
                )
            except ValueError as exc:
                # 不满足确认条件时不能恢复 Agent。
                raise HTTPException(
                    status_code=409,
                    detail="工单确认失败，请检查动作状态",
                ) from exc

            if decision_result is None:
                # 用户没有明确确认或取消。
                raise TicketDecisionRequired()

            if decision_result["decision"] == "approve":
                config["configurable"]["confirmed_action_id"] = decision_result["action_id"]
                config["configurable"]["approval_token"] = decision_result["approval_token"]
                resume_value = {
                    "decisions": [
                        {"type": "approve"},
                    ]
                }
            else:
                resume_value = {
                    "decisions": [
                        {
                            "type": "reject",
                            "message": "用户取消了本次工单创建。",
                        }
                    ]
                }

            input = Command(resume=resume_value)

        else:
            # 其他 Agent 或其他类型中断，保持原有处理方式。
            input = Command(
                resume=_hitl_resume_value(
                    user_input.message,
                    interrupt.value,
                )
            )
    else:
        input = {"messages": [HumanMessage(content=user_input.message)]}

    if owner:
        config["configurable"]["support_profile"] = await asyncio.to_thread(
            update_memory, owner, "" if interrupted_tasks else user_input.message
        )
    kwargs = {
        "input": input,
        "config": config,
    }

    return kwargs, run_id
