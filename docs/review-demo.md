# Review demo — Dec 11, 2026

About 8–10 minutes. Practise once end to end the day before.

## Before the review (30 min earlier)

1. Fill the tank, put the soil sensor in a pot of **dry** soil, keep a glass of water nearby.
2. Plug the receiver (or the node, if LoRa hasn't arrived) into the laptop.
3. Start the gateway from the repository folder:
   ```powershell
   .\start.ps1
   ```
4. Open http://localhost:8000 → Settings → Node link → pick the COM port → Apply.
5. Check: node online, soil and tank values sensible, weather shows "Live forecast".
6. Leave the simulator **on** (it shows scale) — it's labelled "Simulated" everywhere.

## Script

| # | Show | Say |
|---|---|---|
| 1 | Architecture diagram ([architecture.md](architecture.md)) | Last review's concern: one controller can't cover a large farm. Answer: many cheap LoRa nodes, one gateway. |
| 2 | Hardware: node + receiver | Node only measures and obeys. Raw values go to the gateway; calibration lives on the dashboard. |
| 3 | Nodes page | Nodes are discovered automatically. Register: name, zone, tank height. |
| 4 | Overview → zone card | Live soil, tank, pump. Open **"Why 30 % today?"**: base 35 %, tomorrow's ET₀ and rain move it. |
| 5 | Water the pot / let it dry | Pump switches on below the threshold and off at the stop level, by itself. |
| 6 | Manual 2 min | Manual override, then automatic control returns. |
| 7 | **Turn Wi-Fi off**, press refresh on Weather | "Cached forecast": the system keeps adjusting with the saved forecast. Pump control never needed the internet. |
| 8 | Simulated field | Same software running three more nodes: how it scales to more zones. |
| 9 | Carry the node across the room (LoRa) | Readings keep coming, no cable. |
| 10 | Roadmap ([roadmap.md](roadmap.md)) | Raspberry Pi gateway, separate land/water nodes with valves, ML forecast for long offline periods, BMP280, RTC, GSM alerts. |

## Demo mode (scenarios on cue)

The weather won't change during the review, so **Demo** (Full view, admins
only) makes the environment up while the real node, relay and pump react.
Fields with a real node use a **virtual soil** that dries with the heat, gets
wetter in rain and rises while the real pump runs. A yellow DEMO banner shows
on every screen and Telegram alerts start with `[DEMO]`.

Still protected: the node's own dry-tank cut-off and the maximum run time.
Keep the pump in water and the ultrasonic sensor aimed at the water.

Suggested story (set time speed to ×20 so each step takes seconds):

| # | Do | What happens | Say |
|---|---|---|---|
| 1 | **Start demo**, scenario *Normal*, soil 45 % | Threshold at the crop level, pump off | Baseline. |
| 2 | Scenario **Hot summer** | Threshold rises (evaporation +10); the soil dries; the **real pump starts**, stops at the stop level | Hot, dry tomorrow → water earlier. |
| 3 | Scenario **Heavy rain tomorrow**, soil 20 % | Threshold drops to 15 %; the pump stays off even though the soil is dry | We don't water before rain. |
| 4 | Scenario **Raining now** | Virtual soil rises without the pump | Rain does the job. |
| 5 | Internet: **Saved forecast** → **Offline prediction** → **No forecast** | Status chip goes offline; the ML model predicts tomorrow; then the crop's fixed level | Watering never needed the internet. |
| 6 | Faults: **Empty the tank** | Pump blocked, critical alert (also on Telegram) | Protects the pump from running dry. |
| 7 | Faults: **Make it fail**, then **Bring it back** | Node offline, alert, the pump stops itself within 60 s | Pump commands are leases. |
| 8 | **End demo** | Real weather and sensors are back | |

The weather sliders fine-tune any scenario (temperature, humidity, rain tomorrow and its chance, rain now).

## If something goes wrong

| Problem | Fix |
|---|---|
| Node offline | Check the COM port in Settings; close Arduino serial monitor; replug USB. |
| Soil reads 0 % or 100 % | Calibrate on the node page (Set dry in air, Set wet in water). |
| Pump runs when it should be off | Flip `RELAY_ACTIVE_HIGH` in `config.h`, reflash. |
| Tank % wrong | Re-measure tank height (sensor face to bottom) on the node page. |
| LoRa not working | Fall back to the USB cable (`LINK_LORA 0`) — the dashboard works identically. |

## Likely questions

- **Why not a fixed threshold?** It ignores tomorrow. Rain tomorrow → lower threshold, so we don't water before rain. Hot/dry → raise it, so crops don't get stressed.
- **What if the internet is down?** The forecast is cached (5-7 days ahead), so short outages change nothing. Long outages fall back to the crop threshold today, and to a local ML prediction in phase 3.
- **What if the gateway crashes while the pump is on?** Pump commands are 60-second leases; the node switches the pump off by itself.
- **How many nodes can one gateway handle?** Dozens: each sends a ~60-byte packet every few seconds to minutes. Reporting interval is configurable per node.
- **Why 866 MHz?** India's 865–867 MHz band is licence-free for low-power devices.
