# Architecture

## The problem with a single controller

A typical smart-irrigation project wires every sensor to one board and
switches the pump at a fixed soil-moisture value (for example "below 30 %").
That has two problems:

1. **It does not scale.** Wires cannot reach across a large farm.
2. **It ignores the weather.** Watering tonight before tomorrow's rain wastes
   water; a fixed value is too low before a hot, dry, windy day.

## NeerMithran 2.0

```
 Land node 1   Land node 2   Land node N        Water node
 soil moisture soil moisture soil moisture      tank level (ultrasonic)
 (+ DHT11)                                      relay → pump
      \             |             /                  |
       \____________|____________/__________________/
                      LoRa 866 MHz (2-5 km)
                              |
                   Receiver (Nano + E220) ── USB
                              |
                 Gateway  (laptop today → Raspberry Pi 4B)
        ┌─────────────────────┼──────────────────────────┐
     Storage            Weather service              Decision engine
     SQLite             Open-Meteo forecast          dynamic threshold
     readings,          + offline cache              per zone, pump
     events,            (+ ML fallback, phase 3)     leases, safety
     forecasts                                       rules
        └─────────────────────┼──────────────────────────┘
                              |
                 Local web dashboard (works without internet)
```

### Field nodes
Small, simple and cheap: they measure and report, and obey pump commands.
Raw values (soil ADC, ultrasonic distance) are sent as-is; the gateway turns
them into percentages using calibration set on the dashboard, so a node never
needs reflashing to change a tank size or recalibrate a sensor.

Each node protects itself even if the gateway disappears: pump commands are
**leases** that expire, the pump never runs more than 30 minutes continuously,
and the tank-dry cut-off is stored on the node.

### Link
The [NeerMithran Link Protocol](protocol.md) is a short text line with a
checksum. It works the same over a USB cable and over LoRa (Ebyte E220 in
transparent mode). Pump and configuration commands are acknowledged and
retried.

### Gateway
One Python process (FastAPI) that:

- discovers nodes and keeps track of which are online;
- stores every reading and every forecast in SQLite;
- downloads tomorrow's forecast (temperature, rain, evapotranspiration);
- computes each zone's **dynamic threshold** and decides on the pump;
- serves the dashboard and pushes live updates over WebSocket.

### Dynamic threshold

```
threshold = crop base
          + drying adjustment   ← tomorrow's evapotranspiration (ET₀)
          − rain adjustment     ← expected rain × probability
          (clamped between 15 % and 75 %)
pump on  below threshold
pump off at threshold + 8 %     (hysteresis: no rapid on/off)
```

Every adjustment is shown on the dashboard in plain words, for example
"35 % → 30 % because tomorrow is mild (ET₀ 2.7 mm); 2 mm rain expected (49 %)".

### Offline operation

| Internet | Weather used | Effect |
|---|---|---|
| Available | Live forecast, refreshed hourly | Full dynamic threshold |
| Down | Last saved forecast while it still covers tomorrow | Dynamic threshold continues |
| Down for days | None | Crop base threshold (phase 3: local ML prediction) |

Everything else — data collection, pump control, the dashboard — runs on the
gateway itself and never needs the internet.
