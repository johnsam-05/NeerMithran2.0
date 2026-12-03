# NeerMithran 2.0

Offline-first, multi-node smart irrigation for large farms.

Field nodes measure soil moisture, air conditions and water-tank level and
report over LoRa to a central gateway. The gateway adjusts each zone's
irrigation threshold from **tomorrow's weather forecast** instead of using a
fixed cut-off, controls the pumps, and serves a local dashboard that keeps
working without internet.

- [Architecture](docs/architecture.md)
- [Link protocol](docs/protocol.md)
- [Wiring](docs/wiring.md)
- [Review demo script](docs/review-demo.md)
- [Roadmap](docs/roadmap.md)

## Repository layout

| Path | What it is |
|---|---|
| `firmware/` | Arduino sketches: field node and LoRa receiver |
| `gateway/` | Python gateway: link, storage, weather, decision engine, API |
| `dashboard/` | React web dashboard served by the gateway |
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

Open http://localhost:8000. The simulated field starts automatically, so the
dashboard works before any hardware is connected.

To connect the real node, flash it ([firmware/README.md](firmware/README.md)),
then pick its COM port in **Settings → Node link**.

## Tests

```powershell
cd gateway
.venv\Scripts\python -m pytest
```

## Branching

- `main`: stable, demo-ready versions (tagged)
- `develop`: integration branch
- `feature/*`, `fix/*`, `docs/*`: short-lived branches merged into `develop`
