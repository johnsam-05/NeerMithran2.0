"""AI helper: the real Gemini request against a local stand-in for the API (no internet, no key)."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from neermithran.assistant import FALLBACK_MODEL, MODEL, SYSTEM, FarmAssistant


def reply(text="Soil is fine.", finish="STOP", thought=None):
    parts = [{"text": thought, "thought": True}] if thought else []
    parts += [{"text": text}] if text else []
    return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": finish}]}


@pytest.fixture
def fake_api(monkeypatch):
    seen = {"requests": [], "status": 200, "body": reply()}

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
            status, body = seen.get("per_model", {}).get(self.path.split("/")[-1].split(":")[0], (seen["status"], seen["body"]))
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NM_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    yield seen
    server.shutdown()


def test_request_shape_and_answer(fake_api):
    helper = FarmAssistant(lambda: "AIza-test")
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello!"}]
    answer = asyncio.run(helper.answer("Is the soil dry?", "Zone 1 soil 40%", history, "Amma"))
    assert answer == "Soil is fine."
    req = fake_api["requests"][0]
    assert req["path"] == f"/v1beta/models/{MODEL}:generateContent"  # key is not in the URL
    assert req["headers"]["x-goog-api-key"] == "AIza-test"
    body = req["body"]
    assert body["systemInstruction"] == {"parts": [{"text": SYSTEM}]}
    assert body["contents"][:2] == [
        {"role": "user", "parts": [{"text": "hi"}]},
        {"role": "model", "parts": [{"text": "Hello!"}]},
    ]
    last = body["contents"][-1]
    assert last["role"] == "user"
    assert "<farm_data>\nZone 1 soil 40%\n</farm_data>" in last["parts"][0]["text"]
    assert "Amma asks: Is the soil dry?" in last["parts"][0]["text"]


def test_thoughts_are_skipped(fake_api):
    fake_api["body"] = reply("Water tomorrow.", thought="Let me think about the soil")
    assert asyncio.run(FarmAssistant(lambda: "k").answer("q", "data", [])) == "Water tomorrow."


def test_blocked_and_errors_fall_back(fake_api):
    helper = FarmAssistant(lambda: "AIza-test")
    fake_api["body"] = reply(text=None, finish="SAFETY")
    assert "can't help" in asyncio.run(helper.answer("q", "data", []))
    fake_api["body"] = {"promptFeedback": {"blockReason": "OTHER"}}
    assert "can't help" in asyncio.run(helper.answer("q", "data", []))

    fake_api["status"] = 400
    fake_api["body"] = {"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT",
                                  "details": [{"reason": "API_KEY_INVALID"}]}}
    assert asyncio.run(helper.answer("q", "data", [])) is None
    assert helper.last_error == "The Gemini API key was rejected."

    fake_api["status"] = 429
    fake_api["body"] = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}
    assert asyncio.run(helper.answer("q", "data", [])) is None
    assert "Too many" in helper.last_error


def test_no_internet(monkeypatch):
    monkeypatch.setenv("NM_GEMINI_BASE_URL", "http://127.0.0.1:9")  # nothing listens there
    helper = FarmAssistant(lambda: "AIza-test")
    assert asyncio.run(helper.answer("q", "data", [])) is None
    assert helper.last_error == "No internet connection to the AI service."


def test_availability(monkeypatch):
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert not FarmAssistant(lambda: None).available()
    assert FarmAssistant(lambda: "AIza-x").available()
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-env")
    assert FarmAssistant(lambda: None).available()


def test_busy_model_falls_back_to_flash_lite(fake_api):
    fake_api["per_model"] = {
        MODEL: (503, {"error": {"code": 503, "message": "This model is currently experiencing high demand."}}),
        FALLBACK_MODEL: (200, reply("Tank is half full.")),
    }
    helper = FarmAssistant(lambda: "AIza-test")
    assert asyncio.run(helper.answer("q", "data", [])) == "Tank is half full."
    assert [r["path"].split("/")[-1] for r in fake_api["requests"]] == [
        f"{MODEL}:generateContent", f"{FALLBACK_MODEL}:generateContent"]
    assert helper.last_error is None


def test_rejected_key_does_not_try_another_model(fake_api):
    fake_api["status"] = 400
    fake_api["body"] = {"error": {"code": 400, "details": [{"reason": "API_KEY_INVALID"}]}}
    assert asyncio.run(FarmAssistant(lambda: "bad").answer("q", "data", [])) is None
    assert len(fake_api["requests"]) == 1
