import logging
import warnings
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain_core._api import LangChainBetaWarning
from langchain_core.messages import AIMessage, AnyMessage
from langchain_core.runnables import RunnableConfig
from langfuse import Langfuse  # type: ignore[import-untyped]
from langsmith import Client as LangsmithClient

from agents import DEFAULT_AGENT, AgentGraph, get_agent, get_all_agent_info, load_agent
from core import settings
from memory import initialize_database, initialize_store
from schema import (
    ChatHistory,
    ChatHistoryInput,
    ChatMessage,
    Feedback,
    FeedbackResponse,
    ServiceMetadata,
    StreamInput,
    UserInput,
)
from service.utils import langchain_to_chat_message

from service.agent_input import _handle_input
from service.confirmation import (
    TicketDecisionRequired,
    _decide_ticket_interrupt,
    _extract_ticket_interrupt,
    _format_interrupt,
    _hitl_resume_value,
    _save_ticket_interrupt,
)
from service.streaming import _create_ai_message, message_generator
from customer_support.trace_service import start_run, finish_run
from customer_support.conversation_lock import (
    ConversationBusy, ConversationLockUnavailable, conversation_lock,
)
from agents.tool_call_limit import is_limit_message, limit_error

warnings.filterwarnings("ignore", category=LangChainBetaWarning)
logger = logging.getLogger(__name__)


def custom_generate_unique_id(route: APIRoute) -> str:
    """Generate idiomatic operation IDs for OpenAPI client generation."""
    return route.name


def verify_bearer(
    http_auth: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(description="Please provide AUTH_SECRET api key.", auto_error=False)),
    ],
) -> None:
    if not settings.AUTH_SECRET:
        return
    auth_secret = settings.AUTH_SECRET.get_secret_value()
    if not http_auth or http_auth.credentials != auth_secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Configurable lifespan that initializes the appropriate database checkpointer, store,
    and agents with async loading - for example for starting up MCP clients.
    """
    try:
        # Initialize both checkpointer (for short-term memory) and store (for long-term memory)
        async with initialize_database() as saver, initialize_store() as store:
            # Set up both components
            if hasattr(saver, "setup"):  # ignore: union-attr
                await saver.setup()
            # Only setup store for Postgres as InMemoryStore doesn't need setup
            if hasattr(store, "setup"):  # ignore: union-attr
                await store.setup()

            if not settings.AUTH_SECRET:
                logger.warning(
                    "AUTH_SECRET is not configured — all API endpoints are unauthenticated. "
                    "Set AUTH_SECRET in your environment to enable bearer token authentication."
                )

            # Configure agents with both memory components and async loading
            agents = get_all_agent_info()
            for a in agents:
                try:
                    await load_agent(a.key)
                    logger.info(f"Agent loaded: {a.key}")
                except Exception as e:
                    logger.error(f"Failed to load agent {a.key}: {e}")
                    # Continue with other agents rather than failing startup

                agent = get_agent(a.key)
                # Set checkpointer for thread-scoped memory (conversation history)
                agent.checkpointer = saver
                # Set store for long-term memory (cross-conversation knowledge)
                agent.store = store
            yield
    except Exception as e:
        logger.error(f"Error during database/store/agents initialization: {e}")
        raise


app = FastAPI(lifespan=lifespan, generate_unique_id_function=custom_generate_unique_id)
router = APIRouter(dependencies=[Depends(verify_bearer)])


@router.get("/info")
async def info() -> ServiceMetadata:
    models = list(settings.AVAILABLE_MODELS)
    models.sort()
    return ServiceMetadata(
        agents=get_all_agent_info(),
        models=models,
        default_agent=DEFAULT_AGENT,
        default_model=settings.DEFAULT_MODEL,
    )


@router.post("/{agent_id}/invoke", operation_id="invoke_with_agent_id")
@router.post("/invoke")
async def invoke(user_input: UserInput, agent_id: str = DEFAULT_AGENT) -> ChatMessage:
    """
    Invoke an agent with user input to retrieve a final response.

    If agent_id is not provided, the default agent will be used.
    Use thread_id to persist and continue a multi-turn conversation. run_id kwarg
    is also attached to messages for recording feedback.
    Use user_id to persist and continue a conversation across multiple threads.
    """
    # NOTE: Currently this only returns the last message or interrupt.
    # In the case of an agent outputting multiple AIMessages (such as the background step
    # in interrupt-agent, or a tool step in research-assistant), it's omitted. Arguably,
    # you'd want to include it. You could update the API to return a list of ChatMessages
    # in that case.
    thread_id = user_input.thread_id or str(uuid4())
    try:
        async with conversation_lock(thread_id):
            return await _invoke_with_lock(user_input, agent_id, thread_id)
    except ConversationBusy as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ConversationLockUnavailable as error:
        raise HTTPException(status_code=503, detail="会话锁暂不可用，请稍后重试") from error


async def _invoke_with_lock(user_input: UserInput, agent_id: str, thread_id: str) -> ChatMessage:
    agent: AgentGraph = get_agent(agent_id)
    try:
        kwargs, run_id = await _handle_input(
            user_input,
            agent,
            agent_id,
            resolved_thread_id=thread_id,
        )
    except TicketDecisionRequired:
        return ChatMessage(
            type="ai",
            content="当前有一个工单等待确认，请回复“确认”或“取消”。",
        )

    trace_token = await start_run(
        run_id=str(run_id), thread_id=kwargs["config"]["configurable"]["thread_id"], agent_id=agent_id
    )
    trace_status = "completed"
    trace_error = None
    try:
        response_events: list[tuple[str, Any]] = await agent.ainvoke(**kwargs, stream_mode=["updates", "values"])  # type: ignore # fmt: skip
        output = None
        for response_type, response in response_events:
            if response_type == "updates" and "__interrupt__" in response:
                interrupt = response["__interrupt__"][0]

                if agent_id == "customer-support":
                    if _extract_ticket_interrupt(interrupt) is not None and (
                        not user_input.thread_id or not user_input.user_id
                    ):
                        raise ValueError("工单确认必须提供 thread_id 和 user_id")
                    await _save_ticket_interrupt(
                        interrupt=interrupt,
                        config=kwargs["config"],
                    )

                output = langchain_to_chat_message(
                    AIMessage(content=_format_interrupt(interrupt.value))
                )
                trace_status = "interrupted"
                break
        if output is None:
            for response_type, response in reversed(response_events):
                if response_type == "values":
                    if is_limit_message(response["messages"][-1]):
                        raise limit_error()
                    output = langchain_to_chat_message(response["messages"][-1])
                    break
        if output is None:
            event_types = [response_type for response_type, _ in response_events]
            raise ValueError(f"No final values or interrupt event found: {event_types}")

        output.run_id = str(run_id)
        return output
    except ToolCallLimitExceededError as error:
        trace_status = "failed"
        trace_error = type(error).__name__
        logger.warning("Agent 工具调用达到本次运行上限：run_id=%s", run_id)
        raise HTTPException(
            status_code=429,
            detail="本次请求的工具调用次数已达上限，请缩小问题范围后重试。",
        ) from error
    except Exception as e:
        trace_status = "failed"
        trace_error = type(e).__name__
        logger.error(f"An exception occurred: {e}")
        raise HTTPException(status_code=500, detail="Unexpected error")
    except BaseException:
        trace_status = "cancelled"
        raise
    finally:
        await finish_run(trace_token, run_id=str(run_id), status=trace_status, error_type=trace_error)


def _sse_response_example() -> dict[int | str, Any]:
    return {
        status.HTTP_200_OK: {
            "description": "Server Sent Event Response",
            "content": {
                "text/event-stream": {
                    "example": "data: {'type': 'token', 'content': 'Hello'}\n\ndata: {'type': 'token', 'content': ' World'}\n\ndata: [DONE]\n\n",
                    "schema": {"type": "string"},
                }
            },
        }
    }


@router.post(
    "/{agent_id}/stream",
    response_class=StreamingResponse,
    responses=_sse_response_example(),
    operation_id="stream_with_agent_id",
)
@router.post("/stream", response_class=StreamingResponse, responses=_sse_response_example())
async def stream(user_input: StreamInput, agent_id: str = DEFAULT_AGENT) -> StreamingResponse:
    """
    Stream an agent's response to a user input, including intermediate messages and tokens.

    If agent_id is not provided, the default agent will be used.
    Use thread_id to persist and continue a multi-turn conversation. run_id kwarg
    is also attached to all messages for recording feedback.
    Use user_id to persist and continue a conversation across multiple threads.

    Set `stream_tokens=false` to return intermediate messages but not token-by-token.
    """
    return StreamingResponse(
        message_generator(user_input, agent_id),
        media_type="text/event-stream",
    )


@router.post("/feedback")
async def feedback(feedback: Feedback) -> FeedbackResponse:
    """
    Record feedback for a run to LangSmith.

    This is a simple wrapper for the LangSmith create_feedback API, so the
    credentials can be stored and managed in the service rather than the client.
    See: https://api.smith.langchain.com/redoc#tag/feedback/operation/create_feedback_api_v1_feedback_post
    """
    client = LangsmithClient()
    kwargs = feedback.kwargs or {}
    client.create_feedback(
        run_id=feedback.run_id,
        key=feedback.key,
        score=feedback.score,
        **kwargs,
    )
    return FeedbackResponse()


@router.post("/history")
async def history(input: ChatHistoryInput) -> ChatHistory:
    """
    Get chat history.
    """
    # TODO: Hard-coding DEFAULT_AGENT here is wonky
    agent: AgentGraph = get_agent(DEFAULT_AGENT)
    try:
        state_snapshot = await agent.aget_state(
            config=RunnableConfig(configurable={"thread_id": input.thread_id})
        )
        messages: list[AnyMessage] = state_snapshot.values["messages"]
        chat_messages: list[ChatMessage] = [langchain_to_chat_message(m) for m in messages]
        return ChatHistory(messages=chat_messages)
    except Exception as e:
        logger.error(f"An exception occurred: {e}")
        raise HTTPException(status_code=500, detail="Unexpected error")


@app.get("/health")
async def health_check():
    """Health check endpoint."""

    health_status = {"status": "ok"}

    if settings.LANGFUSE_TRACING:
        try:
            langfuse = Langfuse()
            health_status["langfuse"] = "connected" if langfuse.auth_check() else "disconnected"
        except Exception as e:
            logger.error(f"Langfuse connection error: {e}")
            health_status["langfuse"] = "disconnected"

    return health_status


@app.get("/ready")
def readiness_check():
    """Readiness probe that also verifies the configured business database."""
    import os

    if os.getenv("BUSINESS_DATABASE_TYPE", "sqlite").lower() != "mysql":
        return {"status": "ready", "business_database": "sqlite"}
    try:
        from customer_support.mysql_store import database_healthcheck

        return database_healthcheck()
    except Exception as error:
        logger.error("Business database readiness check failed: %s", error)
        raise HTTPException(status_code=503, detail="Business database is not ready") from error


@app.get("/database/tables")
def database_tables():
    """List tables for the local read-only database learning page."""
    from customer_support.mysql_store import list_database_tables

    return {"tables": list_database_tables()}


@app.get("/database/tables/{table}")
def database_table_rows(
    table: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    order_alias: str | None = None,
):
    """Return a read-only page; arbitrary SQL and write operations are not exposed."""
    from customer_support.mysql_store import browse_database_table

    try:
        return browse_database_table(table, limit, offset, order_alias)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


app.include_router(router)
