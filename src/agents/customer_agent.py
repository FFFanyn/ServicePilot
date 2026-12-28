"""DeepSeek-only customer-support agent."""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    # 直接执行文件时，避免同目录 agents.py 遮蔽 agents 包。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain.agents import create_agent
from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
    ModelRequest,
    ModelResponse,
    wrap_model_call,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.graph.state import CompiledStateGraph

from agents.lazy_agent import LazyLoadingAgent
from agents.middleware.order_input_guard import order_input_guard
from agents.middleware.tool_call_limit import PerRunToolCallLimit
from agents.middleware.tool_trace import tool_trace_middleware
from agents.prompts.customer import SYSTEM_PROMPT
from infrastructure.llm.deepseek import build_deepseek_model as _build_deepseek_model
from infrastructure.mcp.client import EXPECTED_TOOLS, load_order_tools, orders_enabled
from memory.context import conversation_context
from observability.tracing import record_route
from orchestration.controller import isolate_read_failure, multi_intent
from orchestration.router import QuestionRouter, RouteDecision
from tools import CUSTOMER_SUPPORT_TOOLS

logger = logging.getLogger(__name__)
question_router = QuestionRouter()


def _forced_tool_for_message(message: str) -> str | None:
    """保留旧接口，供现有测试和评测脚本使用。"""
    return question_router.route(message).tool_name


@wrap_model_call
async def deterministic_tool_routing(
    request: ModelRequest,
    handler,
) -> ModelResponse:
    """Force a tool only when the latest user intent and required fields are clear."""
    state_messages = request.state.get("messages", []) if request.state else []
    messages = state_messages or request.messages
    if not messages:
        logger.debug("Deterministic routing inspected: no messages")
        return await handler(request)

    latest_message = messages[-1]
    content = latest_message.content
    logger.debug(
        "Deterministic routing inspected: message_type=%s, content_type=%s",
        type(latest_message).__name__,
        type(content).__name__,
    )
    if not isinstance(latest_message, HumanMessage):
        return await handler(request)
    if not isinstance(content, str):
        return await handler(request)
    decision = question_router.route(content)
    if (
        decision.tool_name == "get_order_status"
        and re.search(r"物流|延迟|到哪", content)
        and any(tool.name == "get_logistics_status" for tool in request.tools)
    ):
        decision = RouteDecision(
            intent="order_query",
            tool_name="get_logistics_status",
            reason="包含完整订单验证信息，且明确查询物流状态或延迟",
        )
    await record_route(decision)
    tool_name = decision.tool_name
    logger.debug(
        "Deterministic routing candidate: intent=%s, tool=%s, reason=%s",
        decision.intent,
        decision.tool_name,
        decision.reason,
    )
    if tool_name is None:
        return await handler(request)

    selected_tools = [tool for tool in request.tools if tool.name == tool_name]
    if not selected_tools:
        return await handler(request)
    logger.info("Deterministic tool routing selected: %s", tool_name)
    return await handler(
        request.override(
            tools=selected_tools,
            tool_choice=tool_name,
        )
    )


def build_customer_support_graph(
    model: BaseChatModel, extra_tools=None, *, tools=None
) -> CompiledStateGraph:
    """Build the tool-calling graph; injecting the model keeps it testable."""
    selected_tools = list(CUSTOMER_SUPPORT_TOOLS if tools is None else tools) + list(
        extra_tools or []
    )
    names = [tool.name for tool in selected_tools]
    if len(names) != len(set(names)):
        raise ValueError("客服工具名称重复")
    return create_agent(
        model=model,
        tools=selected_tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=[
            multi_intent,
            deterministic_tool_routing,
            conversation_context,
            PerRunToolCallLimit(run_limit=5, exit_behavior="error"),
            isolate_read_failure,
            tool_trace_middleware,
            order_input_guard,
            HumanInTheLoopMiddleware(
                interrupt_on={
                    "create_support_ticket": {
                        "allowed_decisions": ["approve", "reject"],
                        "description": "创建客服工单属于写入操作，需要用户明确确认。",
                    }
                }
            ),
        ],
        name="customer-support-deepseek",
    )


def create_deepseek_graph() -> CompiledStateGraph:
    """Factory for the service and LangGraph development server."""
    return build_customer_support_graph(_build_deepseek_model())


class CustomerSupportAgent(LazyLoadingAgent):
    """Run the customer-support graph exclusively through DeepSeek."""

    async def load(self) -> None:
        if orders_enabled():
            model = _build_deepseek_model()
            mcp_tools = await load_order_tools()
            local_tools = [
                tool for tool in CUSTOMER_SUPPORT_TOOLS if tool.name not in EXPECTED_TOOLS
            ]
            self._graph = build_customer_support_graph(model, tools=[*local_tools, *mcp_tools])
        else:
            self._graph = create_deepseek_graph()
        self._loaded = True
        logger.info("Customer support mode: DeepSeek (deepseek-flash)")


customer_support_agent = CustomerSupportAgent()


if __name__ == "__main__":
    # 从项目根目录执行：python src/agents/customer_support_agent.py
    from openai import APIConnectionError, APIStatusError, APITimeoutError

    try:
        model = _build_deepseek_model()
        print("正在测试 DeepSeek API（deepseek-flash）……", flush=True)
        response = model.invoke([HumanMessage(content="请只回复：连接成功")])
        if not response.content:
            raise ValueError("API 返回了空内容")
    except APITimeoutError:
        print("连接失败：请求超时，请检查网络或稍后重试。", file=sys.stderr)
        sys.exit(1)
    except APIConnectionError:
        print("连接失败：无法访问 DeepSeek API，请检查网络和代理配置。", file=sys.stderr)
        sys.exit(1)
    except APIStatusError as exc:
        print(
            f"连接失败：API 返回 HTTP {exc.status_code}，请检查密钥、余额及模型权限。",
            file=sys.stderr,
        )
        sys.exit(1)
    except ValueError as exc:
        print(f"测试失败：{exc}", file=sys.stderr)
        sys.exit(1)
    else:
        print(f"API 连通成功，模型回复：{response.content}")
