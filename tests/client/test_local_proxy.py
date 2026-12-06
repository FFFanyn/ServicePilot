"""Loopback HTTP calls must work even when environment proxies are broken."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from client import AgentClient
from client.client import use_environment_proxy


@pytest.fixture
def local_service(monkeypatch):
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.setenv(key, "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    monkeypatch.delenv("AUTH_SECRET", raising=False)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, value, content_type="application/json"):
            data = value.encode() if isinstance(value, str) else json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.reply(
                {
                    "agents": [{"key": "test-agent", "description": "local"}],
                    "models": ["gpt-5-nano"],
                    "default_agent": "test-agent",
                    "default_model": "gpt-5-nano",
                }
            )

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            message = {"type": "ai", "content": "local reply"}
            if self.path.endswith("/stream"):
                event = json.dumps({"type": "message", "content": message})
                self.reply("data: " + event + "\n\ndata: [DONE]\n\n", "text/event-stream")
            elif self.path == "/history":
                self.reply({"messages": [message]})
            elif self.path == "/feedback":
                self.reply({"status": "success"})
            else:
                self.reply(message)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_sync_client_bypasses_broken_proxy(local_service):
    client = AgentClient(local_service, timeout=3)
    assert client.info.default_agent == "test-agent"
    assert client.invoke("hello").content == "local reply"
    assert client.get_history("thread").messages[0].content == "local reply"
    assert list(client.stream("hello"))[0].content == "local reply"


@pytest.mark.asyncio
async def test_async_client_bypasses_broken_proxy(local_service):
    client = AgentClient(local_service, timeout=3)
    assert (await client.ainvoke("hello")).content == "local reply"
    messages = [message async for message in client.astream("hello")]
    assert messages[0].content == "local reply"
    await client.acreate_feedback("run", "score", 1)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8080",
        "http://LOCALHOST.:8080",
        "http://127.0.0.1:8080",
        "http://127.0.0.2:8080",
        "http://[::1]:8080",
        "http://0.0.0.0:8080",
    ],
)
def test_loopback_addresses_bypass_proxy(url):
    assert use_environment_proxy(url) is False


@pytest.mark.parametrize("url", ["https://example.com", "http://localhost.example.com"])
def test_remote_addresses_keep_environment_proxy(url):
    assert use_environment_proxy(url) is True
