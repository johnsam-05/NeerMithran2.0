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
 (+ DHT11)                                      relay → 2 pumps
      \             |             /                  |
       \____________|____________/__________________/
                      LoRa 866 MHz (heard up to 401 m)
                              |
                   Receiver (Nano + E220) ── USB
                              |
                 Gateway  (Python program on a laptop)
        ┌─────────────────────┼──────────────────────────┐
     Storage            Weather service              Decision engine
     SQLite             Open-Meteo forecast          dynamic threshold
     readings,          + offline cache              per zone, pump
     events,            (+ offline forecast model)   leases, safety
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

Link quality is measured from that traffic: every frame carries the node's
own sequence number, so gaps show lost frames (a large jump back is a node
restart, not loss), and each command's confirm time runs from the first send
to its ACK. The Network page shows these per node for the last hour and in
total. Its capacity planner uses Semtech's time-on-air formula and the
pure-ALOHA model, a calculation on the safe side (it ignores the capture
effect), and is labelled as such.

### Gateway
One Python process (FastAPI) that:

- discovers nodes and keeps track of which are online;
- stores every reading and every forecast in SQLite;
- downloads tomorrow's forecast (temperature, rain, evapotranspiration);
- computes each zone's **dynamic threshold** and decides on the pump;
- serves the dashboard and pushes live updates over WebSocket;
- checks every API call against the logged-in account (admin or user);
- runs the Telegram bot: status and pump commands, and warnings pushed to
  linked phones (see [telegram.md](telegram.md)).

### Dynamic threshold

```
threshold = crop base
          + drying adjustment   ← tomorrow's evapotranspiration (ET₀)
          − rain adjustment     ← rain expected today or tomorrow × probability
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
| Down for days | Local prediction from the field's DHT11 + season | Dynamic threshold continues |
| Never been online | None | Crop base threshold |

### Offline forecast model

The gateway keeps six years of observed weather for the farm (Open-Meteo
archive, downloaded once and topped up while online). From it, it trains a
small model that predicts tomorrow's evaporation (ridge regression) and chance
of rain (logistic regression) from the date and the field's own temperature
and humidity readings. It is plain Python, so it runs without extra
libraries, and is tested on the most recent year, which it does
not see while training. Trained on 26 Dec 2026: evaporation error 0.69 mm vs 0.88 mm
for seasonal averages; rain/no-rain right on 65 % of days vs 61 %.

### Water-savings report

The Insights page replays past seasons hour by hour with a simple soil model
and three ways of watering: a daily timer, a fixed-threshold sensor, and
NeerMithran's dynamic threshold. From January 2022 to
20 December 2026 NeerMithran used 43 % less water than the timer and 1.8 % less
than a fixed threshold, mainly by not watering just before rain. The
sensor gives most of the saving; the forecast adds a smaller saving on top. Both
are upper bounds: the replay uses the weather that really came as its "forecast",
and the timer ignores rain.

Everything else — data collection, pump control, the dashboard — runs on the
gateway itself and never needs the internet.
