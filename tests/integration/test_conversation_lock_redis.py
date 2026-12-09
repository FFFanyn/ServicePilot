"""需要本地 Redis；只使用随机测试键，不清理其他数据。"""

import asyncio
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage
from langchain_core.language_models import FakeMessagesListChatModel
from langchain_core.messages import ToolCall
from langgraph.checkpoint.memory import MemorySaver
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis

from customer_support.conversation_lock import ConversationBusy, ConversationLock
from schema import StreamInput, UserInput
import service.service as service
import service.streaming as streaming
import service.agent_input as agent_input
import customer_support.tools as support_tools
import customer_support.mysql_store as mysql_store
from agents.customer_support_agent import build_customer_support_graph

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_exclusion_ownership_and_expiry():
    client = Redis(host="127.0.0.1", port=6379, socket_timeout=2)
    name = "test-" + uuid4().hex
    first = ConversationLock(client, name, ttl_ms=350)
    other = ConversationLock(client, name, ttl_ms=350)
    independent = ConversationLock(client, name + "-other", ttl_ms=350)
    try:
        assert await first.acquire()
        assert not await other.acquire()
        assert await independent.acquire()
        assert not await other.release()
        assert not await other.renew()
        await asyncio.sleep(0.45)
        assert await other.acquire()
        assert not await first.release()
        assert not await first.renew()
        assert await other.release()
    finally:
        await first.release()
        await other.release()
        await independent.release()
        await client.aclose()


async def test_automatic_renewal_and_release():
    client = Redis(host="127.0.0.1", port=6379, socket_timeout=2)
    name = "test-" + uuid4().hex
    first = ConversationLock(client, name, ttl_ms=360)
    other = ConversationLock(client, name, ttl_ms=360)
    try:
        async with first:
            await asyncio.sleep(0.8)
            with pytest.raises(ConversationBusy):
                async with other:
                    pass
        async with other:
            assert await client.get(other.key) is not None
        assert await client.get(other.key) is None
    finally:
        await client.aclose()


async def test_invoke_and_stream_same_thread_conflict_before_state(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "false")
    session = "test-" + uuid4().hex
    started, release = asyncio.Event(), asyncio.Event()

    async def state(**kwargs):
        started.set()
        await release.wait()
        return SimpleNamespace(tasks=[])

    agent = SimpleNamespace(aget_state=AsyncMock(side_effect=state),
                            ainvoke=AsyncMock(return_value=[("values", {"messages": [AIMessage(content="ok")]})]))
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    first = asyncio.create_task(service.invoke(UserInput(message="hello", thread_id=session)))
    try:
        await asyncio.wait_for(started.wait(), 2)
        with pytest.raises(HTTPException) as error:
            await service.invoke(UserInput(message="second", thread_id=session))
        assert error.value.status_code == 409
        chunks = [chunk async for chunk in streaming.message_generator(StreamInput(message="third", thread_id=session))]
        assert "当前会话正在处理" in chunks[0]
        assert chunks[-1] == "data: [DONE]\n\n"
        assert agent.aget_state.await_count == 1
    finally:
        release.set()
        await first
    assert (await service.invoke(UserInput(message="again", thread_id=session))).content == "ok"


async def test_stream_close_releases_lock(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "false")
    session = "test-" + uuid4().hex
    async def events(**kwargs):
        yield ("custom", AIMessage(content="first"))
        await asyncio.Event().wait()
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), astream=events)
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    iterator = streaming.message_generator(StreamInput(message="hello", thread_id=session))
    await anext(iterator)
    await iterator.aclose()
    client = Redis(host="127.0.0.1", port=6379, socket_timeout=2)
    try:
        async with ConversationLock(client, session, ttl_ms=300):
            pass
    finally:
        await client.aclose()


async def test_http_same_session_conflict_and_different_session_parallel(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "false")
    session = "test-" + uuid4().hex
    started, release = asyncio.Event(), asyncio.Event()

    async def state(config):
        if config["configurable"]["thread_id"] == session:
            started.set()
            await release.wait()
        return SimpleNamespace(tasks=[])

    agent = SimpleNamespace(aget_state=AsyncMock(side_effect=state),
                            ainvoke=AsyncMock(return_value=[("values", {"messages": [AIMessage(content="ok")]})]))
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    async with AsyncClient(transport=ASGITransport(app=service.app), base_url="http://test") as client:
        first = asyncio.create_task(client.post("/invoke", json={"message": "one", "thread_id": session}))
        try:
            await asyncio.wait_for(started.wait(), 2)
            same = await client.post("/invoke", json={"message": "two", "thread_id": session})
            other = await client.post("/invoke", json={"message": "three", "thread_id": session + "-other"})
            assert same.status_code == 409
            assert other.status_code == 200
            assert other.json()["content"] == "ok"
        finally:
            release.set()
            assert (await first).status_code == 200


class _FakeToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


async def test_real_graph_interrupt_releases_lock_before_confirmation(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("AGENT_TRACE_ENABLED", "false")
    args = {"order_id": "ORD1001", "phone_last4": "8821", "category": "物流", "summary": "延迟"}
    model = _FakeToolModel(responses=[
        AIMessage(content="", tool_calls=[ToolCall(name="create_support_ticket", args=args, id="call-1")]),
        AIMessage(content="已完成"),
    ])
    graph = build_customer_support_graph(model)
    graph.checkpointer = MemorySaver()
    monkeypatch.setattr(service, "get_agent", lambda _: graph)
    save = AsyncMock()
    monkeypatch.setattr(service, "_save_ticket_interrupt", save)
    monkeypatch.setattr(agent_input, "_decide_ticket_interrupt", AsyncMock(return_value={
        "decision": "approve", "action_id": "test-action", "approval_token": "test-token"
    }))
    monkeypatch.setattr(support_tools, "get_order_status", lambda *a: {"ok": True})
    # 工具为同步调用，使用同步假实现，不触碰真实工单。
    from unittest.mock import Mock
    execute = Mock(return_value={"ok": True, "ticket_id": "test-ticket"})
    monkeypatch.setattr(mysql_store, "execute_confirmed_ticket", execute)
    thread = "test-" + uuid4().hex
    first = await service.invoke(UserInput(message="为订单 ORD1001 创建工单，手机号后四位 8821", thread_id=thread, user_id="test-user"))
    assert "确认" in first.content
    save.assert_awaited_once()
    second = await service.invoke(UserInput(message="确认", thread_id=thread, user_id="test-user"))
    assert second.content == "已完成"
    execute.assert_called_once()
