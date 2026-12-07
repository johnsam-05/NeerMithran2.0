"""Optional AI helper for the Telegram bot, using Google Gemini.

Off unless an admin turns it on in Settings → Telegram and gives a Gemini API
key (or the gateway runs with GEMINI_API_KEY set). When it is on, a farmer's
question is sent to Gemini together with a short text summary of the farm
(fields, soil, tank, pump, forecast, recent warnings) – nothing else.

The helper only *reads*: it cannot start or stop pumps. Anything that changes
the farm goes through the bot's explicit commands (/pump, /auto), which are
checked against the user's account like the dashboard.

It calls Gemini's REST API with httpx (already a gateway dependency), so no
extra package is needed. If the key is wrong or there is no internet,
``answer`` returns None and the bot falls back to its keyword answers.
"""

from __future__ import annotations

import logging
import os
from typing import Callable

import httpx

log = logging.getLogger(__name__)

# Alias for Google's newest Flash model, so the bot keeps working when an older
# model is retired. NM_GEMINI_MODEL picks a fixed one (e.g. gemini-3.8-flash).
MODEL = os.environ.get("NM_GEMINI_MODEL") or "gemini-flash-latest"
# When the main model is busy (Google answers 503 "high demand", or it is too
# slow), the question goes to the lighter Flash-Lite model instead.
FALLBACK_MODEL = os.environ.get("NM_GEMINI_FALLBACK_MODEL") or "gemini-flash-lite-latest"
BUSY = {429, 500, 503, 504}
API_URL = "https://generativelanguage.googleapis.com"
ENV_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
BLOCKED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}

SYSTEM = """You are NeerMithran, the helper inside a small farm's smart irrigation system in India. \
You chat with the farmer and their family on Telegram. Many are elderly and not technical.

Each message includes the farm's live data between <farm_data> tags: fields, soil moisture, \
the moisture level at which the pump starts and stops (it changes with the weather forecast), \
water tank level, pump state, tomorrow's weather and recent warnings. Base every statement about \
the farm on that data. If the data does not say something, say you don't know rather than guess.

How to answer:
- Reply in the language the person writes in (often Tamil or English; Tanglish is fine).
- Keep it short: a few plain sentences that fit on a phone screen. No tables or markdown.
- Use everyday words ("the soil is dry", "the tank is almost empty") rather than jargon; \
give percentages when they help.
- You cannot switch the pump yourself. To start or stop it, tell them to send \
"/pump on" or "/pump off" (or "/auto" to go back to automatic watering).
- If a warning looks serious (pump unit offline, tank empty, a sensor fault), say what to check \
on the hardware in simple steps.
- General farming questions are welcome; be practical and say when they should ask a local \
agriculture officer (Krishi Vigyan Kendra) instead."""


def _env_key() -> str | None:
    return next((os.environ[k] for k in ENV_KEYS if os.environ.get(k)), None)


class FarmAssistant:
    model = MODEL

    def __init__(self, get_key: Callable[[], str | None]) -> None:
        self._get_key = get_key
        self.last_error: str | None = None
        self.answer_text: str | None = None

    @staticmethod
    def sdk_installed() -> bool:
        return True  # plain HTTP, nothing extra to install

    @staticmethod
    def env_key_present() -> bool:
        return _env_key() is not None

    def available(self) -> bool:
        return bool(self._get_key() or self.env_key_present())

    async def answer(self, question: str, farm_data: str, history: list[dict], name: str = "") -> str | None:
        key = self._get_key() or _env_key()
        if not key:
            return None
        asker = f"{name} asks" if name else "Question"
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
            for m in history
        ]
        contents.append(
            {"role": "user", "parts": [{"text": f"<farm_data>\n{farm_data}\n</farm_data>\n\n{asker}: {question}"}]}
        )
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}
        models = [self.model] + ([FALLBACK_MODEL] if FALLBACK_MODEL != self.model else [])
        for i, model in enumerate(models):
            busy = await self._ask(model, key, body, timeout=20.0 if i < len(models) - 1 else 40.0)
            if not busy:
                return self.answer_text
            log.info("AI helper: %s busy (%s), trying the next model", model, self.last_error)
        log.warning("AI helper: %s", self.last_error)
        return None

    async def _ask(self, model: str, key: str, body: dict, timeout: float) -> bool:
        """One request. Sets answer_text / last_error; True if worth trying another model."""
        self.answer_text = None
        # The endpoint is pinned; NM_GEMINI_BASE_URL overrides it for tests.
        base_url = os.environ.get("NM_GEMINI_BASE_URL") or API_URL
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{base_url}/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key},  # in a header, never in the URL
                    json=body,
                )
        except httpx.TimeoutException:
            self.last_error = "The AI service is too slow right now."
            return True
        except httpx.TransportError:
            self.last_error = "No internet connection to the AI service."
            return False
        status = response.status_code
        if status == 200:
            self.last_error = None
            self.answer_text = self._text(response.json())
            return False
        if status in (400, 401) and "API_KEY" in response.text:
            self.last_error = "The Gemini API key was rejected."
        elif status == 403:
            self.last_error = "The Gemini API key can't use this model."
        elif status == 429:
            self.last_error = "Too many AI requests – try again in a minute."
        elif status == 503:
            self.last_error = "Gemini is overloaded right now."
        else:
            self.last_error = f"AI service error ({status})."
        if status not in BUSY:
            log.warning("AI helper: %s", self.last_error)
        return status in BUSY

    @staticmethod
    def _text(data: dict) -> str | None:
        sorry = "Sorry, I can't help with that. Send /help to see what I can do."
        if (data.get("promptFeedback") or {}).get("blockReason"):
            return sorry
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        first = candidates[0]
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text and first.get("finishReason") in BLOCKED:
            return sorry
        return text or None
