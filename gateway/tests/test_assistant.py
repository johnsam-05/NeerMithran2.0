"""AI helper: the real SDK request against a local stand-in for the API (no internet, no key)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

pytest.importorskip("anthropic")

from neermithran import assistant as assistant_module  # noqa: E402
from neermithran.assistant import MODEL, FarmAssistant  # noqa: E402


def message(text="Soil is fine.", stop_reason="end_turn"):
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


@pytest.fixture
def fake_api(monkeypatch):
    seen = {"requests": [], "status": 200, "body": message()}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["content-length"])
            seen["requests"].append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(self.rfile.read(length)),
                }
            )
            payload = json.dumps(seen["body"]).encode()
            self.send_response(seen["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NM_ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield seen
    server.shutdown()


def test_request_shape_and_answer(fake_api):
    helper = FarmAssistant(lambda: "sk-ant-test")
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello!"}]
    answer = asyncio.run(helper.answer("Is the soil dry?", "Zone 1 soil 40%", history, "Amma"))
    assert answer == "Soil is fine."
    req = fake_api["requests"][0]
    body = req["body"]
    assert req["path"].startswith("/v1/messages")
    assert req["headers"]["authorization"] == "Bearer sk-ant-test"  # SDK 2.x sends the key as a bearer token
    assert "server-side-fallback-2026-07-01" in req["headers"]["anthropic-beta"]
    assert body["model"] == MODEL and body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "low"}
    assert "thinking" not in body and "temperature" not in body
    assert body["messages"][:2] == history
    last = body["messages"][-1]["content"]
    assert "<farm_data>\nZone 1 soil 40%\n</farm_data>" in last and "Amma asks: Is the soil dry?" in last


def test_refusal_and_errors_fall_back(fake_api):
    helper = FarmAssistant(lambda: "sk-ant-test")
    fake_api["body"] = message(text=None, stop_reason="refusal")
    assert "can't help" in asyncio.run(helper.answer("q", "data", []))

    fake_api["status"] = 401
    fake_api["body"] = {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    assert asyncio.run(helper.answer("q", "data", [])) is None
    assert helper.last_error == "The Anthropic API key was rejected."


def test_availability(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not FarmAssistant(lambda: None).available()
    assert FarmAssistant(lambda: "sk-ant-x").available()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-env")
    assert FarmAssistant(lambda: None).available()
    monkeypatch.setattr(assistant_module.FarmAssistant, "sdk_installed", staticmethod(lambda: False))
    assert not FarmAssistant(lambda: "sk-ant-x").available()
