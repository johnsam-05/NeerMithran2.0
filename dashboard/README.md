# Dashboard

React + TypeScript web dashboard. The gateway serves the built version at
http://localhost:8000, so for normal use you only need to build it once.

```powershell
cd dashboard
npm install
npm run build
```

## Development

Run the gateway, then in another terminal:

```powershell
npm run dev
```

Open http://localhost:5173. API and live updates are proxied to the gateway.

## Pages

| Page | What it does |
|---|---|
| Overview | Zone cards (soil, threshold and why, pump, tank, manual control), weather, history charts, recent activity |
| Nodes | Every node the gateway has heard; register new ones, set zone, tank size, soil calibration |
| Activity | Full event log with level filter |
| Settings | Farm location, serial port / simulator, zones and crops |
