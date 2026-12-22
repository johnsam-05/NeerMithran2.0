"""Telegram bot: farm status, pump control, alerts and an optional AI helper.

- Talks to the Telegram Bot API with long polling (``getUpdates``), so the
  gateway needs no public address: it only makes outgoing HTTPS requests.
  With no internet the bot simply waits and reconnects later; irrigation
  never depends on it.
- A chat must be *linked* to a dashboard account before it can see anything:
  the user presses "Link my Telegram" in the dashboard, gets a one-time code
  and sends ``/link <code>`` to the bot. Linked chats can do what that account
  can do in the dashboard (every account may run pumps and switch Auto).
- Warning and critical gateway events are pushed to linked chats that have
  alerts on. The same message is not repeated within ``ALERT_REPEAT_S``.
- Free-text questions go to Gemini when an admin has enabled the AI helper
  (see ``assistant.py``); otherwise simple keyword matching answers them.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Callable

import httpx

from .assistant import FarmAssistant
from .threshold import base_for

if TYPE_CHECKING:
    from .service import Gateway

log = logging.getLogger(__name__)
# httpx logs every request URL at INFO, and Bot API URLs contain the token.
logging.getLogger("httpx").setLevel(logging.WARNING)

API_BASE = "https://api.telegram.org"
POLL_TIMEOUT_S = 25
LINK_CODE_TTL_S = 600
ALERT_REPEAT_S = 30 * 60
MAX_MESSAGE = 4000  # Telegram's limit is 4096 characters
DEFAULT_PUMP_MIN = 10
MAX_PUMP_MIN = 60
TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,60}$")

DEFAULT_SETTINGS = {"token": "", "enabled": False, "ai_key": "", "ai_enabled": False}

KEYBOARD = {
    "keyboard": [["/status", "/weather"], ["/soil", "/tank"], ["/savings", "/help"]],
    "resize_keyboard": True,
}

HELP = """NeerMithran farm bot

/status – everything at a glance
/soil – soil moisture
/tank – water tank level
/weather – tomorrow's forecast and how it changes watering
/savings – water saved in the last 12 months
/pump on [field] [minutes] – start the pump (default 10 min)
/pump off [field] – stop the pump
/auto [field] – back to automatic watering
/alerts on|off – warnings on this phone
/rangetest – link for the range-test phone app
/rangestop – end a range test
/unlink – disconnect this chat

You can also just ask a question, like "is the soil dry?"."""

NOT_LINKED = (
    "This chat is not linked to the farm yet.\n\n"
    "1. Open the NeerMithran dashboard and log in.\n"
    "2. Go to Settings → Telegram and press \"Link my Telegram\".\n"
    "3. Send the code here like this: /link 123456"
)



def _last_heard(ts: float | None) -> str:
    if not ts:
        return "never heard"
    ago = max(0, time.time() - ts)
    if ago < 90:
        return f"last heard {ago:.0f} s ago"
    if ago < 90 * 60:
        return f"last heard {ago / 60:.0f} min ago"
    return f"last heard {ago / 3600:.1f} h ago"

class TelegramError(Exception):
    """A Bot API call failed. The message never contains the token."""


class TelegramApi:
    """Minimal Bot API client (only what the bot uses)."""

    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self._url = f"{API_BASE}/bot{token}/"
        self._client = client or httpx.AsyncClient(timeout=POLL_TIMEOUT_S + 10)

    async def call(self, method: str, **params: Any) -> Any:
        try:
            res = await self._client.post(self._url + method, json=params)
            data = res.json()
        except httpx.HTTPError as exc:  # str(exc) can include the URL, i.e. the token
            raise TelegramError(f"network error ({type(exc).__name__})") from None
        except ValueError:
            raise TelegramError(f"bad response (HTTP {res.status_code})") from None
        if not data.get("ok"):
            raise TelegramError(data.get("description") or f"HTTP {res.status_code}")
        return data.get("result")

    async def get_me(self) -> dict:
        return await self.call("getMe")

    async def get_updates(self, offset: int, timeout: int = POLL_TIMEOUT_S) -> list[dict]:
        return await self.call("getUpdates", offset=offset, timeout=timeout, allowed_updates=["message"])

    async def send_message(self, chat_id: int, text: str, keyboard: dict | None = None) -> None:
        params: dict[str, Any] = {"chat_id": chat_id, "text": text[:MAX_MESSAGE]}
        if keyboard:
            params["reply_markup"] = keyboard
        await self.call("sendMessage", **params)

    async def close(self) -> None:
        await self._client.aclose()


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value:.0f}%"


def _soil_word(soil: float | None, start: float | None, stop: float | None) -> str:
    if soil is None or start is None:
        return ""
    if soil < start:
        return "dry"
    if stop is not None and soil >= stop:
        return "wet"
    return "fine"


def _tank_word(tank: float | None) -> str:
    if tank is None:
        return ""
    if tank < 20:
        return "low"
    if tank < 60:
        return "half"
    return "good"


class TelegramBot:
    def __init__(
        self,
        gateway: "Gateway",
        api_factory: Callable[[str], Any] = TelegramApi,
        assistant: FarmAssistant | None = None,
    ) -> None:
        self.gw = gateway
        self.db = gateway.db
        self.api_factory = api_factory
        self.assistant = assistant or FarmAssistant(self._ai_key)
        self.api: Any = None
        self.bot_username: str | None = None
        self.connected = False
        self.last_error: str | None = None
        self._task: asyncio.Task | None = None
        self._codes: dict[str, tuple[str, float]] = {}
        self._sent_alerts: dict[str, float] = {}
        self._history: dict[int, deque] = {}

    # ---- settings -----------------------------------------------------------------
    def settings(self) -> dict:
        s = {**DEFAULT_SETTINGS, **(self.db.get_setting("telegram") or {})}
        if s["ai_key"].startswith("sk-ant-"):
            s["ai_key"] = ""  # an Anthropic key from before the switch to Gemini: never send it to Google
        return s

    def _ai_key(self) -> str | None:
        s = self.settings()
        return (s["ai_key"] or None) if s["ai_enabled"] else None

    def ai_on(self) -> bool:
        return self.settings()["ai_enabled"] and self.assistant.available()

    def public_settings(self) -> dict:
        """Settings for the dashboard. Secrets are never sent back, only a hint."""
        s = self.settings()
        return {
            "enabled": s["enabled"],
            "has_token": bool(s["token"]),
            "token_hint": f"…{s['token'][-4:]}" if s["token"] else None,
            "running": self.running,
            "connected": self.connected,
            "bot_username": self.bot_username,
            "last_error": self.last_error,
            "ai": {
                "enabled": s["ai_enabled"],
                "has_key": bool(s["ai_key"]),
                "key_hint": f"…{s['ai_key'][-4:]}" if s["ai_key"] else None,
                "uses_env_key": not s["ai_key"] and self.assistant.env_key_present(),
                "sdk_installed": self.assistant.sdk_installed(),
                "model": self.assistant.model,
            },
            "chats": [self._chat_view(c) for c in self.db.list_chats()],
        }

    @staticmethod
    def _chat_view(chat: dict) -> dict:
        return {
            "chat_id": chat["chat_id"],
            "username": chat["username"],
            "name": chat["name"],
            "alerts": bool(chat["alerts"]),
            "linked_at": chat["linked_at"],
        }

    async def configure(self, **changes: Any) -> dict:
        s = self.settings()
        token = changes.get("token")
        if token is not None:
            token = token.strip()
            if token and not TOKEN_RE.match(token):
                raise ValueError("That doesn't look like a bot token. Copy the whole token from @BotFather.")
            s["token"] = token
        for key in ("enabled", "ai_enabled"):
            if changes.get(key) is not None:
                s[key] = bool(changes[key])
        if changes.get("ai_key") is not None:
            s["ai_key"] = changes["ai_key"].strip()
        if s["enabled"] and not s["token"]:
            raise ValueError("Add the bot token first.")
        self.db.set_setting("telegram", s)
        await self.restart()
        return self.public_settings()

    # ---- lifecycle ----------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        s = self.settings()
        if s["enabled"] and s["token"] and not self.running:
            self._task = asyncio.create_task(self._run(s["token"]))

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        if self.api is not None and hasattr(self.api, "close"):
            await self.api.close()
        self.api = None
        self.connected = False

    async def restart(self) -> None:
        await self.stop()
        self.last_error = None
        self.bot_username = None
        await self.start()

    async def _run(self, token: str) -> None:
        self.api = self.api_factory(token)
        offset = 0
        delay = 5
        while True:
            try:
                if self.bot_username is None:
                    me = await self.api.get_me()
                    self.bot_username = me.get("username")
                    log.info("telegram bot @%s connected", self.bot_username)
                updates = await self.api.get_updates(offset)
                self.connected = True
                self.last_error = None
                delay = 5
                for update in updates:
                    offset = max(offset, update["update_id"] + 1)
                    await self._on_update(update)
            except asyncio.CancelledError:
                raise
            except TelegramError as exc:
                self.connected = False
                if str(exc) != self.last_error:
                    log.warning("telegram: %s", exc)
                self.last_error = str(exc)
                if "Unauthorized" in str(exc) or "Not Found" in str(exc):
                    self.last_error = "Telegram rejected the bot token. Check it in Settings."
                    delay = 300
                await asyncio.sleep(delay)
                delay = min(delay * 2, 120)
            except Exception:  # never let a bad message kill the bot
                log.exception("telegram bot error")
                await asyncio.sleep(5)

    async def _on_update(self, update: dict) -> None:
        msg = update.get("message") or {}
        chat = msg.get("chat") or {}
        text = msg.get("text")
        if not text or "id" not in chat:
            return
        if chat.get("type") != "private":
            await self.send(chat["id"], "Please message me in a private chat.")
            return
        sender = msg.get("from") or {}
        name = " ".join(p for p in (sender.get("first_name"), sender.get("last_name")) if p) or sender.get("username", "")
        reply, keyboard = await self.reply(chat["id"], text, name)
        await self.send(chat["id"], reply, keyboard)

    async def send(self, chat_id: int, text: str, keyboard: dict | None = None) -> bool:
        """Send a message; True if Telegram accepted it."""
        if self.api is None:
            return False
        try:
            await self.api.send_message(chat_id, text, keyboard)
        except TelegramError as exc:
            log.warning("telegram: could not send to %s: %s", chat_id, exc)
            if "blocked" in str(exc) or "chat not found" in str(exc):
                self.db.unlink_chat(chat_id)
            return False
        return True

    # ---- linking ------------------------------------------------------------------
    def create_link_code(self, username: str) -> dict:
        now = time.time()
        self._codes = {c: v for c, v in self._codes.items() if v[1] > now and v[0] != username}
        code = f"{secrets.randbelow(900000) + 100000}"
        self._codes[code] = (username, now + LINK_CODE_TTL_S)
        return {"code": code, "expires_in": LINK_CODE_TTL_S, "bot_username": self.bot_username}

    def _use_code(self, code: str) -> str | None:
        entry = self._codes.pop(code, None)
        if entry is None or entry[1] < time.time():
            return None
        return entry[0]

    # ---- alerts -------------------------------------------------------------------
    def alert(self, level: str, message: str) -> None:
        """Called for every gateway event; pushes warnings to linked chats."""
        if level not in ("warning", "critical") or not self.running:
            return
        now = time.time()
        if now - self._sent_alerts.get(message, 0) < ALERT_REPEAT_S:
            return
        self._sent_alerts = {m: t for m, t in self._sent_alerts.items() if now - t < ALERT_REPEAT_S}
        self._sent_alerts[message] = now  # reserved now, so an instant repeat is skipped
        asyncio.ensure_future(self._push(level, message))

    async def _push(self, level: str, message: str) -> None:
        icon = "🚨" if level == "critical" else "⚠️"
        delivered = False
        for chat in self.db.list_chats():
            if chat["alerts"]:
                delivered = await self.send(chat["chat_id"], f"{icon} {message}") or delivered
        if not delivered:
            # Nobody got it (no linked chat yet, or Telegram unreachable): don't
            # let the repeat filter swallow the next occurrence.
            self._sent_alerts.pop(message, None)

    # ---- conversation -------------------------------------------------------------
    async def reply(self, chat_id: int, text: str, name: str = "") -> tuple[str, dict | None]:
        """The answer to one message (and an optional reply keyboard)."""
        text = text.strip()
        command, args = "", []
        if text.startswith("/"):
            parts = text.split()
            command = parts[0][1:].split("@")[0].lower()
            args = parts[1:]

        if command == "link":
            return self._link(chat_id, args, name), KEYBOARD

        chat = self.db.get_chat(chat_id)
        user = self.gw.auth.get_user(chat["username"]) if chat else None
        if user is None:
            if command in ("start", "help"):
                return "Welcome to NeerMithran!\n\n" + NOT_LINKED, None
            return NOT_LINKED, None

        if command in ("start", "help"):
            greeting = f"Hello {user.display_name}! " if command == "start" else ""
            return greeting + HELP, KEYBOARD
        handlers = {
            "status": lambda: self.status_text(),
            "soil": lambda: self.soil_text(),
            "tank": lambda: self.tank_text(),
            "weather": lambda: self.weather_text(),
        }
        if command in handlers:
            return handlers[command](), None
        if command == "savings":
            return await self.savings_text(), None
        if command == "pump":
            return await self._pump(args, user.display_name), None
        if command == "auto":
            return self._auto(args, user.display_name), None
        if command == "alerts":
            return self._alerts(chat_id, args), None
        if command == "rangetest":
            return await self.gw.rangetest.open(chat_id), None
        if command == "rangestop":
            return await self.gw.rangetest.stop(user.display_name), None
        if command == "unlink":
            self.db.unlink_chat(chat_id)
            self._history.pop(chat_id, None)
            return "This chat is no longer linked. Send /link with a new code to connect again.", {"remove_keyboard": True}
        if command:
            return "I don't know that command.\n\n" + HELP, KEYBOARD
        return await self._question(chat_id, text, user.display_name), None

    def _link(self, chat_id: int, args: list[str], name: str) -> str:
        if not args:
            return "Send the code from the dashboard like this: /link 123456"
        username = self._use_code(args[0])
        if username is None or self.gw.auth.get_user(username) is None:
            return "That code is wrong or has expired. Make a new one in the dashboard (Settings → Telegram)."
        self.db.link_chat(chat_id, username, name)
        user = self.gw.auth.get_user(username)
        self.gw.event("info", "telegram", f"Telegram chat linked to account {username}")
        return f"Linked! Hello {user.display_name if user else username}.\n\n" + HELP

    def _alerts(self, chat_id: int, args: list[str]) -> str:
        if args and args[0].lower() in ("on", "off"):
            on = args[0].lower() == "on"
            self.db.set_chat_alerts(chat_id, on)
            return "Alerts are ON for this chat." if on else "Alerts are OFF. You can still ask for /status."
        chat = self.db.get_chat(chat_id)
        state = "ON" if chat and chat["alerts"] else "OFF"
        return f"Alerts are {state}. Use /alerts on or /alerts off."

    # ---- zones ----------------------------------------------------------------------
    def _zones(self) -> list[dict]:
        return self.gw.zone_list()

    def _pick_zone(self, words: list[str]) -> tuple[dict | None, str | None]:
        zones = self._zones()
        if not zones:
            return None, "No fields are set up yet."
        if words:
            wanted = " ".join(words).lower()
            for z in zones:
                if z["id"].lower() == wanted or z["name"].lower() == wanted:
                    return z, None
            return None, f"I can't find the field \"{' '.join(words)}\". Fields: " + ", ".join(
                f"{z['id']} ({z['name']})" for z in zones
            )
        if len(zones) == 1:
            return zones[0], None
        return None, "Which field? Add its ID, for example: /pump on " + zones[0]["id"] + "\nFields: " + ", ".join(
            f"{z['id']} ({z['name']})" for z in zones
        )

    async def _pump(self, args: list[str], by: str) -> str:
        words = [a.lower() for a in args]
        action = next((w for w in words if w in ("on", "off", "start", "stop")), None)
        if action is None:
            return "Use /pump on [field] [minutes] or /pump off [field]."
        on = action in ("on", "start")
        minutes = DEFAULT_PUMP_MIN
        rest = []
        for arg in args:
            if arg.lower() == action:
                continue
            if re.fullmatch(r"\d+(\.\d+)?", arg):
                minutes = float(arg)
            else:
                rest.append(arg)
        if not 0 < minutes <= MAX_PUMP_MIN:
            return f"Minutes must be between 1 and {MAX_PUMP_MIN}."
        zone, problem = self._pick_zone(rest)
        if zone is None:
            return problem or "Unknown field."
        if zone["monitor_only"]:
            return f"{zone['name']} only measures the soil. It has no pump."
        view = await self.gw.manual_pump(zone["id"], on, minutes, by=f"{by} via Telegram")
        if view is None:
            return "That field no longer exists."
        decision = view.get("decision") or {}
        if on:
            text = f"{zone['name']}: pump ON for {minutes:g} min. It goes back to automatic afterwards."
            if not decision.get("pump_node"):
                text += "\n⚠️ The pump unit is offline, so nothing runs until it comes back."
            elif decision.get("error"):
                text += f"\n⚠️ {decision['error']}"
        else:
            text = f"{zone['name']}: pump OFF. Automatic watering is paused – send /auto {zone['id']} to turn it back on."
        return text

    def _auto(self, args: list[str], by: str) -> str:
        zone, problem = self._pick_zone(args)
        if zone is None:
            return problem or "Unknown field."
        if zone["monitor_only"]:
            return f"{zone['name']} only measures the soil. It has no pump."
        self.gw.update_zone(zone["id"], {"mode": "auto"})
        self.gw.event("info", "pump", f"{zone['name']}: automatic watering ON — by {by} via Telegram", zone_id=zone["id"])
        return f"{zone['name']}: automatic watering is ON."

    # ---- text views -----------------------------------------------------------------
    def zone_lines(self, zone: dict) -> list[str]:
        d = zone.get("decision") or {}
        th = d.get("threshold") or {}
        start, stop = th.get("value"), th.get("stop_at")
        soil, tank = d.get("soil_pct"), d.get("tank_pct")
        pump = "ON 💧" if zone["pump_on"] else "off"
        mode = "automatic" if zone["mode"] == "auto" else "manual (auto off)"
        lines = [f"🌱 {zone['name']} ({zone['crop_label']})"]
        soil_word = _soil_word(soil, start, stop)
        offline = [
            n for n in self.gw.nodes()
            if n["registered"] and not n["online"] and (n["zone_id"] == zone["id"] or n["id"] == zone["pump_unit"])
        ]
        for n in offline:
            lines.append(f"⚠️ {n['name']} is offline – {_last_heard(n.get('last_seen'))}")
        if soil is None:
            lines.append("Soil: no reading right now" + (" (field unit offline)" if offline else ""))
        else:
            lines.append(f"Soil: {_pct(soil)}" + (f" – {soil_word}" if soil_word else ""))
        if start is not None and not zone["monitor_only"]:
            lines.append(f"Pump starts below {start:.0f}% and stops at {stop:.0f}%")
        if tank is not None:
            lines.append(f"Tank: {_pct(tank)} – {_tank_word(tank)}")
        if not zone["monitor_only"]:
            lines.append(f"Pump: {pump} · Watering: {mode}")
        for n in self.gw.nodes():
            battery = (n["latest"] or {}).get("battery_pct")
            if n["zone_id"] == zone["id"] and n["registered"] and battery is not None:
                lines.append(f"🔋 {n['name']}: about {battery:.0f}%")
        if d.get("reason"):
            lines.append(f"Now: {d['reason']}")
        return lines

    def status_text(self) -> str:
        zones = self._zones()
        nodes = self.gw.nodes()
        real = [n for n in nodes if n["registered"]]
        online = sum(1 for n in real if n["online"])
        parts = ["\n".join(self.zone_lines(z)) for z in zones] or ["No fields set up yet."]
        parts.append(f"📡 Field units online: {online} of {len(real)}")
        parts.append(self._tomorrow_line())
        return "\n\n".join(parts)

    def soil_text(self) -> str:
        lines = []
        for z in self._zones():
            d = z.get("decision") or {}
            th = d.get("threshold") or {}
            word = _soil_word(d.get("soil_pct"), th.get("value"), th.get("stop_at"))
            lines.append(f"{z['name']}: {_pct(d.get('soil_pct'))}" + (f" – {word}" if word else " (no reading)"))
        return "Soil moisture\n" + "\n".join(lines or ["No fields set up yet."])

    def tank_text(self) -> str:
        lines = []
        for z in self._zones():
            tank = (z.get("decision") or {}).get("tank_pct")
            if tank is not None:
                lines.append(f"{z['name']}: {_pct(tank)} – {_tank_word(tank)}")
        return "Water tank\n" + "\n".join(lines or ["No tank reading right now (is the pump unit online?)."])

    def _tomorrow(self) -> tuple[dict | None, str]:
        w = self.gw.weather_snapshot()
        return (w.get("tomorrow") or w.get("prediction")), w["source"]

    def _tomorrow_line(self) -> str:
        day, source = self._tomorrow()
        if not day:
            return "🌤 No forecast – watering uses the fixed crop levels."
        bits = [day.get("condition") or "forecast"]
        if day.get("temp_max") is not None:
            bits.append(f"{day['temp_max']:.0f}°C")
        if day.get("rain_mm") is not None:
            rain = f"rain {day['rain_mm']:.0f} mm"
            if day.get("rain_prob") is not None:
                rain += f" ({day['rain_prob']:.0f}%)"
            bits.append(rain)
        note = {"cached": " (saved forecast)", "predicted": " (predicted offline)"}.get(source, "")
        return "🌤 Tomorrow: " + ", ".join(bits) + note

    def weather_text(self) -> str:
        lines = [self._tomorrow_line()]
        for z in self._zones():
            th = (z.get("decision") or {}).get("threshold") or {}
            if th.get("value") is None or z["monitor_only"]:
                continue
            changes = [a for a in th.get("adjustments", []) if a.get("delta")]
            why = "; ".join(f"{a['label']} {a['delta']:+.0f}" for a in changes) or "no change"
            lines.append(f"{z['name']}: crop level {th['base']:.0f}% → waters below {th['value']:.0f}% ({why})")
        return "\n".join(lines)

    async def savings_text(self) -> str:
        zones = [z for z in self._zones() if not z["id"].startswith("SIM")] or self._zones()
        if not zones:
            return "No fields set up yet."
        zone = zones[0]
        base = base_for(zone["crop"], zone["base_override"])
        report = await asyncio.to_thread(self.gw.insights.water_report, base, 12, 1.0)
        if report is None:
            return "No weather history yet. The gateway downloads it the next time it is online."
        timer, fixed = report["saved_vs_timer"], report["saved_vs_fixed"]
        period = report.get("period") or {}
        return (
            f"Water saved – {zone['name']}, 1 acre, {period.get('start', '?')} to {period.get('end', '?')}\n\n"
            f"Compared with a daily timer: {timer['water_pct']:.0f}% less water "
            f"(about {timer['water_litres'] / 1000:,.0f} thousand litres).\n"
            f"Compared with a fixed soil level: {fixed['water_pct']:.1f}% less "
            f"(about {fixed['water_litres'] / 1000:,.0f} thousand litres).\n\n"
            "This is a simulation on real past weather for your farm. See the Insights page for details."
        )

    # ---- free-text questions ------------------------------------------------------
    def farm_context(self) -> str:
        """A plain-text picture of the farm for the AI helper."""
        loc = self.gw.location()
        parts = [f"Farm location: {loc['name']}", time.strftime("Local time: %Y-%m-%d %H:%M")]
        parts += ["\n".join(self.zone_lines(z)) for z in self._zones()]
        parts.append(self.weather_text())
        nodes = self.gw.nodes()
        parts.append(
            "Field units: "
            + (", ".join(f"{n['name']} {'online' if n['online'] else 'OFFLINE'}" for n in nodes if n["registered"]) or "none")
        )
        events = [e for e in self.db.recent_events(30) if e["level"] != "info"][:5]
        if events:
            parts.append(
                "Recent warnings:\n"
                + "\n".join(f"- {time.strftime('%d %b %H:%M', time.localtime(e['ts']))}: {e['message']}" for e in events)
            )
        return "\n\n".join(parts)

    async def _question(self, chat_id: int, text: str, name: str) -> str:
        if self.ai_on():
            history = self._history.setdefault(chat_id, deque(maxlen=12))
            answer = await self.assistant.answer(text, self.farm_context(), list(history), name)
            if answer:
                history.append({"role": "user", "content": text})
                history.append({"role": "assistant", "content": answer})
                return answer
            return self._keyword_answer(text) + "\n\n(The AI helper is not reachable right now.)"
        return self._keyword_answer(text)

    def _keyword_answer(self, text: str) -> str:
        t = text.lower()
        if re.search(r"soil|moist|dry|wet|மண்|ஈரம்", t):
            return self.soil_text()
        if re.search(r"tank|level|தொட்டி", t):
            return self.tank_text()
        if re.search(r"rain|weather|forecast|tomorrow|மழை|வானிலை", t):
            return self.weather_text()
        if re.search(r"sav|saving|litre|liter|சேமி", t):
            return "Send /savings for the water-saving report."
        if re.search(r"pump|motor|water|மோட்டார்|தண்ணீர்", t):
            return self.status_text() + "\n\nTo start or stop the pump: /pump on or /pump off"
        if re.search(r"status|how|farm|field|எப்படி", t):
            return self.status_text()
        return "I didn't understand that.\n\n" + HELP
