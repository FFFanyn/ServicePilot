import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from client import AgentClient

APP_PATH = (Path.cwd() / "src" / "streamlit_app.py").resolve()


@pytest.mark.integration
def test_service_with_deepseek():
    """Requires a running service with a real DeepSeek key; incurs API usage."""
    client = AgentClient(os.getenv("AGENT_URL", "http://127.0.0.1:8080"), agent="customer-support")
    response = client.invoke("你好，请简短介绍你的客服功能。")
    assert response.type == "ai"
    assert response.content


@pytest.mark.integration
def test_service_with_app():
    """Test the app against the real DeepSeek customer-support service."""
    at = AppTest.from_file(str(APP_PATH)).run()
    assert at.chat_message[0].avatar == "assistant"
    welcome = at.chat_message[0].markdown[0].value
    assert "电商智能客服" in welcome
    assert not at.exception

    at.chat_input[0].set_value("你好，请介绍你的客服功能。").run(timeout=90)
    assert at.chat_message[0].avatar == "user"
    assert at.chat_message[0].markdown[0].value == "你好，请介绍你的客服功能。"
    assert at.chat_message[1].avatar == "assistant"
    assert at.chat_message[1].markdown[0].value
    assert not at.exception
