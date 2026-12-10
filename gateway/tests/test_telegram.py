"""Telegram bot: linking, commands, pump control, alerts and the AI fallback (no network)."""

import asyncio
import time

import pytest

from neermithran import telegram
from neermithran.config import Config
from neermithran.service import Gateway
from neermithran.telegram import NOT_LINKED, TelegramBot, TelegramError
from tests.test_api import client, wait_for  # noqa: F401  (fixture)

TOKEN = "123456789:" + "A" * 35
CHAT = 555


class FakeApi:
    def __init__(self, token):
        self.token = token
        self.sent = []
        self.queue = []
        self.fail_with = None

    async def get_me(self):
        return {"username": "farm_test_bot"}

    async def get_updates(self, offset, timeout=0):
        if self.fail_with:
            raise TelegramError(self.fail_with)
        if self.queue:
            batch, self.queue = self.queue, []
            return batch
        await asyncio.sleep(0.01)
        return []

    async def send_message(self, chat_id, text, keyboard=None):
        self.sent.append((chat_id, text))


class FakeAssistant:
    model = "test-model"

    def __init__(self, reply="The soil is fine."):
        self.reply = reply
        self.calls = []

    def available(self):
        return True

    @staticmethod
    def sdk_installed():
        return True

    @staticmethod
    def env_key_present():
        return False

    async def answer(self, question, farm_data, history, name=""):
        self.calls.append((question, farm_data, list(history)))
        return self.reply


@pytest.fixture
def gw(tmp_path):
    gateway = Gateway(Config(host="127.0.0.1", port=0, data_dir=tmp_path, dashboard_dir=tmp_path / "x",
                             weather_refresh_s=3600, control_interval_s=1))
    gateway._seed_defaults()
    gateway.auth.create_user("amma", "secret1", "user", "Amma")
    yield gateway
    gateway.db.close()


def run(coro):
    return asyncio.run(coro)


def linked_bot(gw, assistant=None):
    bot = TelegramBot(gw, FakeApi, assistant or FakeAssistant())
    code = bot.create_link_code("amma")["code"]
    run(bot.reply(CHAT, f"/link {code}", "Amma"))
    return bot


def test_chat_must_be_linked_first(gw):
    bot = TelegramBot(gw, FakeApi, FakeAssistant())
    for text in ("/status", "is the soil dry?", "/pump on"):
        reply, _ = run(bot.reply(CHAT, text))
        assert reply == NOT_LINKED
    assert "Welcome" in run(bot.reply(CHAT, "/start"))[0]


def test_link_code_is_single_use_and_checked(gw):
    bot = TelegramBot(gw, FakeApi, FakeAssistant())
    assert "wrong or has expired" in run(bot.reply(CHAT, "/link 000000"))[0]
    code = bot.create_link_code("amma")["code"]
    assert "Hello Amma" in run(bot.reply(CHAT, f"/link {code}", "Amma"))[0]
    assert gw.db.get_chat(CHAT)["username"] == "amma"
    assert "wrong or has expired" in run(bot.reply(999, f"/link {code}"))[0]
    # a new code replaces the old one for the same account
    first = bot.create_link_code("amma")["code"]
    second = bot.create_link_code("amma")["code"]
    if first != second:
        assert "expired" in run(bot.reply(999, f"/link {first}"))[0]


def test_expired_code(gw, monkeypatch):
    bot = TelegramBot(gw, FakeApi, FakeAssistant())
    code = bot.create_link_code("amma")["code"]
    monkeypatch.setattr(telegram.time, "time", lambda: 10**12)
    assert "expired" in run(bot.reply(CHAT, f"/link {code}"))[0]


def test_status_commands(gw):
    bot = linked_bot(gw)
    status, _ = run(bot.reply(CHAT, "/status"))
    assert "Zone 1" in status and "Field units online" in status and "🌤" in status
    assert "Soil: no reading" in status
    assert "Soil moisture" in run(bot.reply(CHAT, "/soil"))[0]
    assert "Water tank" in run(bot.reply(CHAT, "/tank"))[0]
    assert "🌤" in run(bot.reply(CHAT, "/weather@farm_test_bot"))[0]
    assert "don't know that command" in run(bot.reply(CHAT, "/dance"))[0]
    assert "No weather history" in run(bot.reply(CHAT, "/savings"))[0]


def test_pump_and_auto(gw):
    bot = linked_bot(gw)

    async def scenario():
        reply, _ = await bot.reply(CHAT, "/pump on 5")
        assert "pump ON for 5 min" in reply and "offline" in reply  # no pump node in this test
        assert gw.db.get_zone("Z1")["mode"] == "manual"
        assert gw.zone_runtime("Z1").manual_until > 0
        assert "by Amma via Telegram" in gw.db.recent_events(5)[0]["message"]
        reply, _ = await bot.reply(CHAT, "/pump off Z1")
        assert "pump OFF" in reply and gw.zone_runtime("Z1").manual_until == 0
        assert "between 1 and 60" in (await bot.reply(CHAT, "/pump on 500"))[0]
        assert "can't find the field" in (await bot.reply(CHAT, "/pump on Z9"))[0]
        assert "Use /pump on" in (await bot.reply(CHAT, "/pump"))[0]
        reply, _ = await bot.reply(CHAT, "/auto")
        assert "automatic watering is ON" in reply
        await asyncio.sleep(0)
        assert gw.db.get_zone("Z1")["mode"] == "auto"

    run(scenario())


def test_pump_asks_which_field_when_there_are_several(gw):
    gw.db.create_zone("Z2", "Coconut")
    bot = linked_bot(gw)
    reply, _ = run(bot.reply(CHAT, "/pump on"))
    assert "Which field" in reply and "Z2" in reply


def test_questions_use_ai_with_farm_data_and_history(gw):
    assistant = FakeAssistant("மண் ஈரமாக உள்ளது.")
    bot = linked_bot(gw, assistant)
    gw.db.set_setting("telegram", {"token": TOKEN, "ai_enabled": True})
    assert run(bot.reply(CHAT, "மண் எப்படி இருக்கு?"))[0] == "மண் ஈரமாக உள்ளது."
    run(bot.reply(CHAT, "and the tank?"))
    question, farm_data, history = assistant.calls[-1]
    assert question == "and the tank?"
    assert "Zone 1" in farm_data and "Farm location" in farm_data
    assert [m["role"] for m in history] == ["user", "assistant"]


def test_questions_without_ai_use_keywords(gw):
    assistant = FakeAssistant()
    bot = linked_bot(gw, assistant)  # AI not enabled in settings
    assert "Soil moisture" in run(bot.reply(CHAT, "is the soil dry?"))[0]
    assert "Water tank" in run(bot.reply(CHAT, "tank level?"))[0]
    assert "didn't understand" in run(bot.reply(CHAT, "hello there"))[0]
    assert assistant.calls == []


def test_ai_failure_falls_back(gw):
    bot = linked_bot(gw, FakeAssistant(reply=None))
    gw.db.set_setting("telegram", {"token": TOKEN, "ai_enabled": True})
    reply, _ = run(bot.reply(CHAT, "will it rain tomorrow?"))
    assert "🌤" in reply and "not reachable" in reply


def test_alerts_go_to_linked_chats_once(gw):
    bot = linked_bot(gw)
    gw.telegram = bot

    async def scenario():
        gw.db.set_setting("telegram", {"token": TOKEN, "enabled": True})
        await bot.start()
        await asyncio.sleep(0.05)
        gw.event("warning", "node", "Node Pump unit went offline")
        gw.event("warning", "node", "Node Pump unit went offline")  # repeat within 30 min: skipped
        gw.event("info", "pump", "Zone 1: pump ON")  # info: not pushed
        await asyncio.sleep(0.05)
        assert bot.api.sent == [(CHAT, "⚠️ Node Pump unit went offline")]
        await bot.reply(CHAT, "/alerts off")
        gw.event("critical", "pump", "Zone 1: pump command failed")
        await asyncio.sleep(0.05)
        assert len(bot.api.sent) == 1
        await bot.stop()

    run(scenario())


def test_alert_nobody_received_is_not_counted_as_sent(gw):
    bot = TelegramBot(gw, FakeApi, FakeAssistant())
    gw.telegram = bot

    async def scenario():
        gw.db.set_setting("telegram", {"token": TOKEN, "enabled": True})
        await bot.start()
        await asyncio.sleep(0.05)
        gw.event("warning", "node", "Node N01 went offline")  # no chat linked yet
        await asyncio.sleep(0.05)
        assert bot.api.sent == []
        gw.db.link_chat(CHAT, "amma", "Amma")
        gw.event("warning", "node", "Node N01 went offline")  # must not count as a repeat
        await asyncio.sleep(0.05)
        assert bot.api.sent == [(CHAT, "⚠️ Node N01 went offline")]
        await bot.stop()

    run(scenario())


def test_polling_loop_answers_messages(gw):
    async def scenario():
        bot = TelegramBot(gw, FakeApi, FakeAssistant())
        gw.db.set_setting("telegram", {"token": TOKEN, "enabled": True})
        await bot.start()
        await asyncio.sleep(0.02)
        assert bot.bot_username == "farm_test_bot" and bot.connected
        bot.api.queue = [
            {"update_id": 7, "message": {"chat": {"id": CHAT, "type": "private"}, "text": "/status"}},
            {"update_id": 8, "message": {"chat": {"id": -100, "type": "group"}, "text": "/status"}},
        ]
        await asyncio.sleep(0.05)
        assert bot.api.sent[0] == (CHAT, NOT_LINKED)
        assert bot.api.sent[1][0] == -100 and "private chat" in bot.api.sent[1][1]
        bot.api.fail_with = "Unauthorized"
        await asyncio.sleep(0.05)
        assert not bot.connected and "rejected the bot token" in bot.last_error
        await bot.stop()
        assert not bot.running

    run(scenario())


def test_deleting_the_account_unlinks_its_chats(gw):
    linked_bot(gw)
    gw.auth.delete_user("amma")
    assert gw.db.get_chat(CHAT) is None


def test_configure_validates_and_hides_secrets(gw):
    async def scenario():
        bot = TelegramBot(gw, FakeApi, FakeAssistant())
        with pytest.raises(ValueError):
            await bot.configure(token="not-a-token")
        with pytest.raises(ValueError):
            await bot.configure(enabled=True)
        settings = await bot.configure(token=TOKEN, enabled=True, ai_key="AIza-test-1234", ai_enabled=True)
        assert settings["has_token"] and settings["token_hint"] == "…AAAA"
        assert settings["ai"]["key_hint"] == "…1234"
        assert TOKEN not in str(settings) and "AIza-test-1234" not in str(settings)
        # An Anthropic key saved before the switch to Gemini is ignored, never sent to Google.
        settings = await bot.configure(ai_key="sk-ant-old-9999")
        assert not settings["ai"]["has_key"] and bot._ai_key() is None
        await asyncio.sleep(0.02)
        assert bot.running
        await bot.configure(enabled=False)
        assert not bot.running

    run(scenario())


def test_api_access_rules(client):  # noqa: F811
    assert client.get("/api/telegram").status_code == 200  # admin
    assert client.put("/api/telegram", json={"token": "bad"}).status_code == 400
    assert client.post("/api/telegram/link-code").status_code == 409  # bot off
    client.post("/api/users", json={"username": "amma", "password": "secret1", "role": "user"})
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"username": "amma", "password": "secret1"})
    assert client.get("/api/telegram").status_code == 403
    assert client.put("/api/telegram", json={"enabled": False}).status_code == 403
    me = client.get("/api/telegram/me").json()
    assert me["chats"] == [] and me["enabled"] is False
    client.gateway.db.link_chat(42, "admin", "Admin phone")
    assert client.delete("/api/telegram/chats/42").status_code == 403  # someone else's chat
    client.gateway.db.link_chat(43, "amma", "Amma phone")
    assert client.delete("/api/telegram/chats/43").status_code == 204
    assert client.gateway.db.get_chat(43) is None


def test_bot_api_errors_never_show_the_token():
    import httpx

    def handler(request):
        raise httpx.ConnectError("failed for " + str(request.url))

    api = telegram.TelegramApi(TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(TelegramError) as info:
        run(api.get_me())
    assert TOKEN not in str(info.value) and "AAAA" not in str(info.value)


def test_status_names_offline_field_units(gw):
    bot = linked_bot(gw)
    zone = gw.db.list_zones()[0]
    gw.db.create_node("N01")
    gw.db.update_node("N01", name="Field unit", registered=1, zone_id=zone["id"], last_seen=time.time() - 300)
    gw.online["N01"] = False
    text = bot.status_text()
    assert "⚠️ Field unit is offline – last heard 5 min ago" in text
