# NeerMithran 2.0

Offline-first, multi-node smart irrigation for large farms.

Field nodes measure soil moisture, air conditions and water-tank level and
report over LoRa to a central gateway. The gateway adjusts each zone's
irrigation threshold from **tomorrow's weather forecast** instead of using a
fixed cut-off, controls the pumps, and serves a local dashboard that keeps
working without internet.

- **Accounts**: log in to the dashboard; admins manage settings, users can
  watch the farm and run the pumps.
- **Simple view**: big status sentence, soil and tank in words and one
  Start/Stop button per field, in English or Tamil, for older family members.
  **Full view** keeps every chart and setting.
- **Telegram bot**: status, pump control and warnings on the phone, with an
  optional AI helper that answers questions in plain words.
- **Insights**: water saved vs a timer and a fixed threshold, replayed on
  years of real weather for the farm, and an offline forecast model.
- **Network health**: delivery rate and command confirm time per node,
  measured from the traffic the gateway already sees, plus a LoRa capacity
  planner (how many nodes one gateway can serve at a given radio setting).
- **Demo mode**: admins control the weather, internet, tank and node
  failures to show any scenario on cue, while the real node and pump react.
  Fields with real nodes use a virtual soil; every screen says DEMO.

- [Architecture](docs/architecture.md)
- [Link protocol](docs/protocol.md)
- [Wiring](docs/wiring.md)
- [Schematics: soil node, water node, gateway receiver](docs/schematics/neermithran-schematics.pdf)
- [Build soil node 2](docs/build-soil-node-2.md), [build the water node](docs/build-water-node.md)
- [Telegram bot](docs/telegram.md)
- [Range test phone app](docs/range-app.md)
- [Review demo script](docs/review-demo.md)
- [Roadmap](docs/roadmap.md)

## Repository layout

| Path | What it is |
|---|---|
| `firmware/` | Arduino sketches: field node and LoRa receiver |
| `gateway/` | Python gateway: link, storage, weather, decision engine, API |
| `dashboard/` | React web dashboard served by the gateway |
| `range-app/` | Android app for LoRa range tests (GPS distance per packet) |
| `docs/` | Architecture, protocol, wiring, demo notes |

## Quick start (Windows)

Requirements: Python 3.11+, Node.js 20+, arduino-cli.

Easiest: from the repository folder run

```powershell
.\start.ps1
```

It sets up everything missing on the first run, starts the gateway and opens
the dashboard. The manual steps are:

```powershell
cd gateway
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ..\dashboard
npm install
npm run build
cd ..\gateway
.venv\Scripts\python -m neermithran
```

Open http://localhost:8000. On the first visit the dashboard asks you to
create the **admin account**; add accounts for family members and workers
later in **Settings → Accounts** (new accounts start in the simple view). The
simulated field starts automatically, so the dashboard works before any
hardware is connected.

To get the farm on Telegram, follow [docs/telegram.md](docs/telegram.md).

To connect the real node, flash it ([firmware/README.md](firmware/README.md)),
then pick its COM port in **Settings → Node link**.

## Tests

```powershell
cd gateway
.venv\Scripts\python -m pytest
```

`tools/system_test.py` runs the whole system against simulated nodes (lost node,
empty tank, low battery, gateway restart, sleeping node). `tools/two_node_test.py`
checks two real nodes that send at the same time.

## Branching

- `main`: stable, demo-ready versions (tagged)
- `develop`: integration branch
- `feature/*`, `fix/*`, `docs/*`: short-lived branches merged into `develop`
