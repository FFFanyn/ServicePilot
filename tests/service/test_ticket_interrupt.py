import pytest
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from langgraph.types import Interrupt
from langgraph.types import Command
from schema import StreamInput, UserInput

import service.service as service
import service.agent_input as agent_input
import service.confirmation as confirmation
import service.streaming as streaming
from service.service import _extract_ticket_interrupt


def test_extract_ticket_interrupt():
    arguments = {"order_id": "ORD1001", "category": "物流异常"}
    interrupt = Interrupt(
        value={"action_requests": [{"name": "create_support_ticket", "args": arguments}]},
        id="interrupt-001",
    )

    assert _extract_ticket_interrupt(interrupt) == {
        "interrupt_id": "interrupt-001",
        "tool_name": "create_support_ticket",
        "arguments": arguments,
    }


def test_extract_ticket_interrupt_ignores_other_interrupts():
    assert _extract_ticket_interrupt(Interrupt(value="other", id="interrupt-001")) is None
    interrupt = Interrupt(
        value={"action_requests": [{"name": "other_tool", "args": {}}]}, id="interrupt-001"
    )
    assert _extract_ticket_interrupt(interrupt) is None


def test_extract_ticket_interrupt_rejects_multiple_actions():
    interrupt = Interrupt(value={"action_requests": [{}, {}]}, id="interrupt-001")
    with pytest.raises(ValueError, match="多个工具动作"):
        _extract_ticket_interrupt(interrupt)


@pytest.mark.asyncio
async def test_confirm_ticket_checks_action_before_updating(monkeypatch):
    arguments = {"order_id": "ORD1001"}
    interrupt = Interrupt(
        value={"action_requests": [{"name": "create_support_ticket", "args": arguments}]},
        id="interrupt-001",
    )
    calls = []

    def lookup(**kwargs):
        calls.append("lookup")
        return {"id": "action-001", "user_id": "user-001", "tool_name": "create_support_ticket", "arguments": arguments}

    def decide(**kwargs):
        calls.append("decide")
        assert kwargs["action_id"] == "action-001"
        assert kwargs["decision"] == "approve"
        return True

    monkeypatch.setattr(confirmation, "get_action_by_interrupt_id", lookup)
    monkeypatch.setattr(confirmation, "decide_pending_action", decide)
    monkeypatch.setattr(confirmation, "issue_approval_token", lambda **kwargs: "test-token")
    result = await service._decide_ticket_interrupt(
        interrupt=interrupt,
        config={"configurable": {"thread_id": "thread-001", "user_id": "user-001"}},
        message="确认！",
    )
    assert result == {"action_id": "action-001", "decision": "approve", "approval_token": "test-token"}
    assert calls == ["lookup", "decide"]


@pytest.mark.asyncio
async def test_unclear_ticket_decision_does_not_access_database(monkeypatch):
    interrupt = Interrupt(
        value={"action_requests": [{"name": "create_support_ticket", "args": {}}]},
        id="interrupt-001",
    )

    def unexpected_lookup(**kwargs):
        pytest.fail("不明确的回复不应查询数据库")

    monkeypatch.setattr(confirmation, "get_action_by_interrupt_id", unexpected_lookup)
    assert await service._decide_ticket_interrupt(
        interrupt=interrupt, config={}, message="我再想想"
    ) is None


def ticket_interrupt():
    return Interrupt(
        value={"action_requests": [{"name": "create_support_ticket", "args": {
            "order_id": "ORD1001", "phone_last4": "8821", "category": "物流异常", "summary": "延迟"
        }}]},
        id="interrupt-001",
    )


@pytest.mark.asyncio
async def test_invoke_saves_interrupt_before_showing_prompt(monkeypatch):
    interrupt = ticket_interrupt()
    agent = SimpleNamespace(
        aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])),
        ainvoke=AsyncMock(return_value=[("updates", {"__interrupt__": [interrupt]})]),
    )
    save = AsyncMock()
    monkeypatch.setattr(service, "get_agent", lambda _: agent)
    monkeypatch.setattr(service, "_save_ticket_interrupt", save)
    response = await service.invoke(UserInput(message="工单", thread_id="t", user_id="u"))
    save.assert_awaited_once()
    assert "确认" in response.content
    assert "8821" not in response.content


@pytest.mark.asyncio
async def test_stream_saves_interrupt_before_showing_prompt(monkeypatch):
    interrupt = ticket_interrupt()
    async def stream(*args, **kwargs):
        yield ("updates", {"__interrupt__": [interrupt]})
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[])), astream=stream)
    save = AsyncMock()
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    monkeypatch.setattr(streaming, "_save_ticket_interrupt", save)
    chunks = [chunk async for chunk in service.message_generator(StreamInput(message="工单", thread_id="t", user_id="u"))]
    save.assert_awaited_once()
    messages = [json.loads(chunk[6:]) for chunk in chunks if chunk.startswith("data: {")]
    assert any("确认" in message.get("content", {}).get("content", "") for message in messages)
    assert all("8821" not in json.dumps(message, ensure_ascii=False) for message in messages)


@pytest.mark.asyncio
async def test_handle_input_resumes_only_after_decision(monkeypatch):
    interrupt = ticket_interrupt()
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[SimpleNamespace(interrupts=[interrupt])])))
    decide = AsyncMock(return_value={"action_id": "action-001", "decision": "approve", "approval_token": "test-token"})
    monkeypatch.setattr(agent_input, "_decide_ticket_interrupt", decide)
    kwargs, _ = await service._handle_input(UserInput(message="确认", thread_id="t", user_id="u"), agent)
    decide.assert_awaited_once()
    assert isinstance(kwargs["input"], Command)
    assert kwargs["input"].resume == {"decisions": [{"type": "approve"}]}


@pytest.mark.asyncio
async def test_stream_unclear_decision_does_not_resume(monkeypatch):
    interrupt = ticket_interrupt()
    agent = SimpleNamespace(aget_state=AsyncMock(return_value=SimpleNamespace(tasks=[SimpleNamespace(interrupts=[interrupt])])))
    monkeypatch.setattr(streaming, "get_agent", lambda _: agent)
    chunks = [chunk async for chunk in service.message_generator(StreamInput(message="再想想", thread_id="t", user_id="u"))]
    message = json.loads(chunks[0][6:])
    assert message["type"] == "message"
    assert "确认" in message["content"]["content"]
    assert chunks[-1] == "data: [DONE]\n\n"


@pytest.mark.asyncio
async def test_approved_action_can_resume_after_interruption(monkeypatch):
    interrupt = ticket_interrupt()
    args = interrupt.value["action_requests"][0]["args"]
    monkeypatch.setattr(confirmation, "get_action_by_interrupt_id", lambda **kwargs: {
        "id": "action-001", "user_id": "user-001", "tool_name": "create_support_ticket",
        "arguments": args, "status": "approved",
    })
    monkeypatch.setattr(confirmation, "issue_approval_token", lambda **kwargs: "new-token")
    def unexpected_update(**kwargs):
        pytest.fail("恢复已批准动作时不应重复更新状态")
    monkeypatch.setattr(confirmation, "decide_pending_action", unexpected_update)
    result = await service._decide_ticket_interrupt(
        interrupt=interrupt,
        config={"configurable": {"thread_id": "thread-001", "user_id": "user-001"}},
        message="确认",
    )
    assert result == {"action_id": "action-001", "decision": "approve", "approval_token": "new-token"}
