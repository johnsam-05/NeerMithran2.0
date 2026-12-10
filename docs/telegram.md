# Telegram bot

The gateway can run a Telegram bot so the family can check the farm and get
warnings on their phones. The bot only needs outgoing internet: no port
forwarding or public address. When the internet is down the bot waits and
reconnects later; watering never depends on it.

## 1. Create the bot (admin, once)

1. In Telegram, open [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Pick a display name (e.g. "Our Farm") and a username that ends in `bot`.
3. BotFather replies with a **token** like `123456789:AA…`. Keep it secret:
   anyone with it can act as your bot.
4. In the dashboard: **Settings → Telegram bot**, paste the token, press
   **Save**. The status turns green ("Running as @yourbot") within a few
   seconds if the gateway is online.

The token is stored only in the gateway's database. The API never sends it
back to the dashboard (it shows only the last 4 characters).

## 2. Link each phone

Every dashboard account links its own phone:

1. Log in to the dashboard as that person, open **Settings → My Telegram**.
2. Press **Link my Telegram**. A one-time code appears (valid 10 minutes).
3. On the phone, open the bot, press **Start** and send `/link 123456`.

A linked chat can do what its account can do in the dashboard. Deleting an
account disconnects its chats. Admins see and can disconnect every chat.
Group chats are not supported: use private chats.

## Commands

| Command | What it does |
|---|---|
| `/status` | Every field: soil, pump levels, tank, pump, mode; nodes online; tomorrow |
| `/soil`, `/tank` | Just soil moisture / tank level |
| `/weather` | Tomorrow's forecast and how it moves each field's pump level |
| `/savings` | Water saved over the last 12 months (same model as the Insights page) |
| `/pump on [field] [minutes]` | Start the pump (default 10 min, max 60), then back to automatic |
| `/pump off [field]` | Stop the pump; automatic watering stays paused |
| `/auto [field]` | Automatic watering back on |
| `/alerts on` / `/alerts off` | Warnings for this chat |
| `/unlink` | Disconnect this chat |

`[field]` is the zone ID or name (e.g. `Z1`); it can be left out when there
is only one field. Pump actions are logged with the person's name, e.g.
"Zone 1: manual pump ON for 10 min — by Amma via Telegram".

**Alerts**: every warning and critical event (node offline, tank dry, pump
command failed, sensor fault…) is sent to linked chats with alerts on. The
same message is not repeated within 30 minutes.

## AI helper (optional)

Without it, plain messages like "is the soil dry?" are answered by keyword
matching. With it, the bot answers free questions in the person's own
language (Tamil or English) using Google Gemini (`gemini-flash-latest`, the
newest Flash model; set `NM_GEMINI_MODEL` to pin another one).

1. Create an API key at [Google AI Studio](https://aistudio.google.com/apikey)
   (usage counts against that key's quota and billing).
2. **Settings → Telegram bot → AI helper**: paste the key, press **Save key**.
   Alternatively start the gateway with `GEMINI_API_KEY` set and tick
   "AI helper switched on".

Nothing extra to install: the gateway calls Gemini's web API directly.

What is sent: the question, the last few messages of that chat, and a short
text summary of the farm (fields, soil, tank, pump, forecast, the last five
warnings). Nothing else from the database. The helper can only read: it
cannot switch pumps and tells people to use `/pump`. If the key is wrong,
there is no internet, or Gemini blocks the answer, the bot falls back to its
keyword answers (or says it can't help). An Anthropic key saved before the
switch to Gemini is ignored and never sent to Google.
