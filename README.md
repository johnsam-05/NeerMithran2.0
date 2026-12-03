# NeerMithran 2.0

Offline-first, multi-node smart irrigation for large farms.

Field nodes measure soil moisture, air conditions and water-tank level and
report over LoRa to a central gateway. The gateway adjusts each zone's
irrigation threshold from **tomorrow's weather forecast** instead of using a
fixed cut-off, controls the pumps, and serves a local dashboard that keeps
working without internet.

> Status: early development. See [docs/roadmap.md](docs/roadmap.md).

## Repository layout

| Path | What it is |
|---|---|
| `firmware/` | Arduino sketches for field nodes and the LoRa receiver |
| `gateway/` | Python gateway: radio link, storage, weather, decision engine, API |
| `dashboard/` | React web dashboard served by the gateway |
| `docs/` | Architecture, protocol, wiring and demo notes |
