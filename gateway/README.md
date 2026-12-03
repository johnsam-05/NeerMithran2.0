# Gateway

Python service that runs on the laptop today and on the Raspberry Pi later.
It talks to nodes, stores data in SQLite, downloads the forecast, decides
when to irrigate, and serves the dashboard.

| Module | Job |
|---|---|
| `protocol.py` | NMP v1 frame encode/decode ([spec](../docs/protocol.md)) |
| `link.py` | Serial transport, frame routing, acknowledged commands |
| `simulator.py` | Virtual field with land and water nodes |
| `weather.py` | Open-Meteo forecast, offline cache, place search |
| `threshold.py` | Weather-aware dynamic threshold |
| `controller.py` | Pump on/off rules per zone |
| `service.py` | Ties everything together; live updates |
| `api.py` | REST + WebSocket API, serves the built dashboard |
| `auth.py` | Accounts, login sessions, who may do what |
| `smoothing.py` | Running median for noisy sensor values |
| `history.py`, `insights.py` | Weather history download, offline model, water report |
| `forecast_model.py`, `backtest.py` | Offline forecast model; timer/fixed/dynamic replay |
| `telegram.py` | Telegram bot: commands, phone linking, alerts ([guide](../docs/telegram.md)) |
| `assistant.py` | Optional Claude helper for free-text Telegram questions |

## Setup

```powershell
cd gateway
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
# optional, for the Telegram AI helper:
.venv\Scripts\pip install "anthropic>=2.17"
```

## Run

```powershell
.venv\Scripts\python -m neermithran
```

Open http://localhost:8000. Data is stored in `data/neermithran.db` at the
repository root.

## Test

```powershell
.venv\Scripts\python -m pytest
```
