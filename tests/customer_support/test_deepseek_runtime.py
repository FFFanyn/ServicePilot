"""Ensure the service cannot silently switch to a canned response."""

from unittest.mock import patch

import pytest

from agents.agents import DEFAULT_AGENT, get_all_agent_info
from agents.customer_support_agent import CustomerSupportAgent, _build_deepseek_model
from core import settings


def test_only_customer_support_is_registered():
    assert [agent.key for agent in get_all_agent_info()] == [DEFAULT_AGENT]
    assert DEFAULT_AGENT == "customer-support"


@pytest.mark.asyncio
async def test_missing_key_fails_instead_of_loading_fallback(monkeypatch):
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", None)
    agent = CustomerSupportAgent()
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        await agent.load()
    assert not agent._loaded
    assert agent._graph is None


@pytest.mark.asyncio
async def test_load_uses_deepseek_model():
    with patch("agents.customer_support_agent.build_customer_support_graph") as build:
        agent = CustomerSupportAgent()
        await agent.load()
        model = build.call_args.args[0]
        assert model.model_name == "deepseek-flash"
        assert model.extra_body == {"thinking": {"type": "disabled"}}
        assert agent.get_graph() is build.return_value


def test_connection_check_uses_same_model_configuration():
    model = _build_deepseek_model()
    assert model.model_name == "deepseek-flash"
    assert model.streaming is True
    assert model.request_timeout == 60
