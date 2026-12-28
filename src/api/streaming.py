"""将 Agent 事件转换为 SSE 消息。"""

import inspect
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langgraph.types import Interrupt

from agents import DEFAULT_AGENT, AgentGraph, get_agent
from agents.middleware.tool_call_limit import is_limit_message, limit_error
from api.agent_input import _handle_input
from api.confirmation import (
    TicketDecisionRequired,
    _extract_ticket_interrupt,
    _format_interrupt,
    _save_ticket_interrupt,
)
from api.utils import (
    convert_message_content_to_string,
    langchain_to_chat_message,
    remove_tool_calls,
)
from infrastructure.redis.conversation_lock import (
    ConversationBusy,
    ConversationLockUnavailable,
    conversation_lock,
)
from observability.tracing import finish_run, start_run
from schema import ChatMessage, StreamInput

logger = logging.getLogger(__name__)


async def message_generator(
    user_input: StreamInput, agent_id: str = DEFAULT_AGENT
) -> AsyncGenerator[str, None]:
    """
    Generate a stream of messages from the agent.

    This is the workhorse method for the /stream endpoint.
    """
    thread_id = user_input.thread_id or str(uuid4())
    try:
        async with conversation_lock(thread_id):
            async for chunk in _message_generator_with_lock(user_input, agent_id, thread_id):
                yield chunk
    except (ConversationBusy, ConversationLockUnavailable) as error:
        message = (
            str(error) if isinstance(error, ConversationBusy) else "会话锁暂不可用，请稍后重试"
        )
        yield f"data: {json.dumps({'type': 'error', 'content': message}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"


async def _message_generator_with_lock(
    user_input: StreamInput,
    agent_id: str,
    thread_id: str,
) -> AsyncGenerator[str, None]:
    agent: AgentGraph = get_agent(agent_id)
    try:
        kwargs, run_id = await _handle_input(
            user_input, agent, agent_id, resolved_thread_id=thread_id
        )
    except TicketDecisionRequired:
        message = ChatMessage(type="ai", content="当前有一个工单等待确认，请回复“确认”或“取消”。")
        yield f"data: {json.dumps({'type': 'message', 'content': message.model_dump()}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return
    except HTTPException:
        yield f"data: {json.dumps({'type': 'error', 'content': '工单确认失败，请检查动作状态'}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return
    except Exception:
        logger.error("处理工单确认失败")
        yield f"data: {json.dumps({'type': 'error', 'content': '工单确认服务暂不可用'}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return

    trace_token = await start_run(
        run_id=str(run_id),
        thread_id=kwargs["config"]["configurable"]["thread_id"],
        agent_id=agent_id,
    )
    trace_status = "completed"
    trace_error = None
    try:
        # Process streamed events from the graph and yield messages over the SSE stream.
        async for stream_event in agent.astream(
            **kwargs, stream_mode=["updates", "messages", "custom"], subgraphs=True
        ):
            if not isinstance(stream_event, tuple):
                continue
            # Handle different stream event structures based on subgraphs
            if len(stream_event) == 3:
                # With subgraphs=True: (node_path, stream_mode, event)
                _, stream_mode, event = stream_event
            else:
                # Without subgraphs: (stream_mode, event)
                stream_mode, event = stream_event
            new_messages = []
            if stream_mode == "updates":
                for node, updates in event.items():
                    # A simple approach to handle agent interrupts.
                    # In a more sophisticated implementation, we could add
                    # some structured ChatMessage type to return the interrupt value.
                    if node == "__interrupt__":
                        interrupt: Interrupt
                        for interrupt in updates:
                            if agent_id == "customer-support":
                                if _extract_ticket_interrupt(interrupt) is not None and (
                                    not user_input.thread_id or not user_input.user_id
                                ):
                                    raise ValueError("工单确认必须提供 thread_id 和 user_id")
                                await _save_ticket_interrupt(
                                    interrupt=interrupt, config=kwargs["config"]
                                )
                            trace_status = "interrupted"
                            new_messages.append(
                                AIMessage(content=_format_interrupt(interrupt.value))
                            )
                        continue
                    updates = updates or {}
                    update_messages = updates.get("messages", [])
                    # special cases for using langgraph-supervisor library
                    if "supervisor" in node or "sub-agent" in node:
                        # the only tools that come from the actual agent are the handoff and handback tools
                        if isinstance(update_messages[-1], ToolMessage):
                            if "sub-agent" in node and len(update_messages) > 1:
                                # If this is a sub-agent, we want to keep the last 2 messages - the handback tool, and it's result
                                update_messages = update_messages[-2:]
                            else:
                                # If this is a supervisor, we want to keep the last message only - the handoff result. The tool comes from the 'agent' node.
                                update_messages = [update_messages[-1]]
                        else:
                            update_messages = []
                    new_messages.extend(update_messages)

            if stream_mode == "custom":
                new_messages = [event]

            # LangGraph streaming may emit tuples: (field_name, field_value)
            # e.g. ('content', <str>), ('tool_calls', [ToolCall,...]), ('additional_kwargs', {...}), etc.
            # We accumulate only supported fields into `parts` and skip unsupported metadata.
            # More info at: https://langchain-ai.github.io/langgraph/cloud/how-tos/stream_messages/
            processed_messages = []
            current_message: dict[str, Any] = {}
            for message in new_messages:
                if isinstance(message, tuple):
                    key, value = message
                    # Store parts in temporary dict
                    current_message[key] = value
                else:
                    # Add complete message if we have one in progress
                    if current_message:
                        processed_messages.append(_create_ai_message(current_message))
                        current_message = {}
                    processed_messages.append(message)

            # Add any remaining message parts
            if current_message:
                processed_messages.append(_create_ai_message(current_message))

            for message in processed_messages:
                if is_limit_message(message):
                    raise limit_error()
                try:
                    chat_message = langchain_to_chat_message(message)
                    chat_message.run_id = str(run_id)
                except Exception as e:
                    logger.error(f"Error parsing message: {e}")
                    yield f"data: {json.dumps({'type': 'error', 'content': 'Unexpected error'})}\n\n"
                    continue
                # LangGraph re-sends the input message, which feels weird, so drop it
                if chat_message.type == "human" and chat_message.content == user_input.message:
                    continue
                yield f"data: {json.dumps({'type': 'message', 'content': chat_message.model_dump()})}\n\n"

            if stream_mode == "messages":
                if not user_input.stream_tokens:
                    continue
                msg, metadata = event
                if "skip_stream" in metadata.get("tags", []):
                    continue
                # For some reason, astream("messages") causes non-LLM nodes to send extra messages.
                # Drop them.
                if not isinstance(msg, AIMessageChunk):
                    continue
                content = remove_tool_calls(msg.content)
                if content:
                    # Empty content in the context of OpenAI usually means
                    # that the model is asking for a tool to be invoked.
                    # So we only print non-empty content.
                    yield f"data: {json.dumps({'type': 'token', 'content': convert_message_content_to_string(content)})}\n\n"
    except ToolCallLimitExceededError as error:
        trace_status = "failed"
        trace_error = type(error).__name__
        logger.warning("Agent 工具调用达到本次运行上限：run_id=%s", run_id)
        yield f"data: {json.dumps({'type': 'error', 'content': '本次请求的工具调用次数已达上限，请缩小问题范围后重试。'}, ensure_ascii=False)}\n\n"
    except Exception as e:
        trace_status = "failed"
        trace_error = type(e).__name__
        logger.error(f"Error in message generator: {e}")
        yield f"data: {json.dumps({'type': 'error', 'content': 'Internal server error'})}\n\n"
    except BaseException:
        trace_status = "cancelled"
        raise
    finally:
        await finish_run(
            trace_token, run_id=str(run_id), status=trace_status, error_type=trace_error
        )
    yield "data: [DONE]\n\n"


def _create_ai_message(parts: dict) -> AIMessage:
    sig = inspect.signature(AIMessage)
    valid_keys = set(sig.parameters)
    filtered = {k: v for k, v in parts.items() if k in valid_keys}
    return AIMessage(**filtered)
