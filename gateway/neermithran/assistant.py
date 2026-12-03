"""Optional AI helper for the Telegram bot, using Claude.

Off unless an admin turns it on in Settings → Telegram and gives an Anthropic
API key (or the gateway runs with ANTHROPIC_API_KEY set). When it is on, a
farmer's question is sent to Claude together with a short text summary of the
farm (fields, soil, tank, pump, forecast, recent warnings) – nothing else.

The helper only *reads*: it cannot start or stop pumps. Anything that changes
the farm goes through the bot's explicit commands (/pump, /auto), which are
checked against the user's account like the dashboard.

Needs the ``anthropic`` package (``pip install neermithran-gateway[ai]``).
If it is missing, the key is wrong, or there is no internet, ``answer`` returns
None and the bot falls back to its keyword answers.
"""

from __future__ import annotations

import logging
import os
from typing import Callable

log = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
API_URL = "https://api.anthropic.com"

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


class FarmAssistant:
    model = MODEL

    def __init__(self, get_key: Callable[[], str | None]) -> None:
        self._get_key = get_key
        self._client = None
        self._client_key: str | None = None
        self.last_error: str | None = None

    @staticmethod
    def sdk_installed() -> bool:
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    @staticmethod
    def env_key_present() -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY"))

    def available(self) -> bool:
        return self.sdk_installed() and bool(self._get_key() or self.env_key_present())

    def _client_for(self, key: str | None):
        import anthropic

        if self._client is None or key != self._client_key:
            # No key given: the SDK reads ANTHROPIC_API_KEY from the environment.
            # The endpoint is pinned (not taken from ANTHROPIC_BASE_URL, which other tools on
            # the same computer may set); NM_ANTHROPIC_BASE_URL overrides it for tests.
            base_url = os.environ.get("NM_ANTHROPIC_BASE_URL") or API_URL
            self._client = anthropic.AsyncAnthropic(api_key=key, base_url=base_url, timeout=60.0, max_retries=1)
            self._client_key = key
        return self._client

    async def answer(self, question: str, farm_data: str, history: list[dict], name: str = "") -> str | None:
        try:
            import anthropic
        except ImportError:
            return None
        asker = f"{name} asks" if name else "Question"
        messages = [
            *history,
            {"role": "user", "content": f"<farm_data>\n{farm_data}\n</farm_data>\n\n{asker}: {question}"},
        ]
        try:
            client = self._client_for(self._get_key())
            response = await client.beta.messages.create(
                model=self.model,
                max_tokens=4000,
                system=SYSTEM,
                messages=messages,
                output_config={"effort": "low"},
                # If the model declines, retry on a fallback model in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError:
            self.last_error = "The Anthropic API key was rejected."
        except anthropic.PermissionDeniedError:
            self.last_error = "The Anthropic API key can't use this model."
        except anthropic.RateLimitError:
            self.last_error = "Too many AI requests – try again in a minute."
        except anthropic.APIStatusError as exc:
            self.last_error = f"AI service error ({exc.status_code})."
        except anthropic.APIConnectionError:
            self.last_error = "No internet connection to the AI service."
        else:
            self.last_error = None
            if response.stop_reason == "refusal":
                return "Sorry, I can't help with that. Send /help to see what I can do."
            text = "".join(block.text for block in response.content if block.type == "text").strip()
            return text or None
        log.warning("AI helper: %s", self.last_error)
        return None
