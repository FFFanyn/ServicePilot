import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage

from customer_support.conversation_lock import ConversationLock, ConversationLockUnavailable
from schema import StreamInput, UserInput
import service.service as service
import service.streaming as streaming


@pytest.mark.asyncio
async def test_lost_lease_cancels_owner():
    client = SimpleNamespace(set=AsyncMock(return_value=True), eval=AsyncMock(return_value=0))
    lock = ConversationLock(client, "session", ttl_ms=300)
    with pytest.raises(ConversationLockUnavailable):
        async with lock:
            await asyncio.sleep(1)
    assert lock.lost


@pytest.mark.asyncio
async def test_redis_failure_blocks_before_state_access(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    get_agent = AsyncMock()
    monkeypatch.setattr(service, "get_agent", get_agent)
    with pytest.raises(HTTPException) as result:
        await service.invoke(UserInput(message="你好", thread_id="t"))
    assert result.value.status_code == 503
    get_agent.assert_not_called()


@pytest.mark.asyncio
async def test_stream_lock_failure_is_sse_error(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    chunks = [chunk async for chunk in streaming.message_generator(StreamInput(message="你好"))]
    assert "会话锁暂不可用" in chunks[0]
    assert chunks[-1] == "data: [DONE]\n\n"


@pytest.mark.asyncio
async def test_missing_thread_id_preserves_original_confirmation_validation(monkeypatch):
    monkeypatch.setenv("SESSION_LOCK_ENABLED", "false")
    from langgraph.types import Interrupt
    interrupt = Interrupt(value={"action_requests": [{"name": "create_support_ticket", "args": {}}]}, id="i")
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[SimpleNamespace(interrupts=[interrupt])])), ainvoke=AsyncMock())
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    with pytest.raises(HTTPException) as result:
        await service.invoke(UserInput(message="确认", user_id="u"))
    assert result.value.status_code == 400
    agent.ainvoke.assert_not_awaited()
