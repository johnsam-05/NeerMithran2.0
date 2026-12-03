# Wiring — demo node (Arduino Nano)

The demo node combines a land node and a water node: soil moisture, DHT11,
ultrasonic tank sensor, and a relay that switches the pump. Pin numbers match
`firmware/node/config.h`.

## Sensors and relay

| Part | Part pin | Nano pin |
|---|---|---|
| Soil moisture sensor | VCC | 5V |
| | GND | GND |
| | AO (analog out) | **A3** |
| DHT11 (3-pin module) | VCC / + | 5V |
| | GND / − | GND |
| | DATA / S | **D3** |
| HC-SR04 ultrasonic | VCC | 5V |
| | GND | GND |
| | TRIG | **D9** |
| | ECHO | **D10** |
| Relay module | VCC | 5V |
| | GND | GND |
| | IN | **D8** |

A bare 4-pin DHT11 (not on a module) needs a 10 kΩ resistor between DATA and 5V.

## Pump circuit

The pump gets its **own power supply**. Never power it from the Nano.

```
 Pump supply (+) ──────────► Relay COM
 Relay NO ─────────────────► Pump (+)
 Pump (−) ─────────────────► Pump supply (−)
```

`NO` (normally open) means the pump is off whenever the relay is unpowered,
which is the safe default.

The firmware is set for an active-high relay board (`RELAY_ACTIVE_HIGH 1`),
which is what the demo relay is. Many other relay modules are active-low. If the pump runs when the dashboard
says OFF, flip `RELAY_ACTIVE_HIGH` in `config.h` and flash again. Test this
with the pump unplugged first: watch the relay LED and listen for the click.

## Ultrasonic sensor placement

Mount the HC-SR04 on top of the tank, facing straight down at the water.
On the dashboard, enter:

- **Tank height**: distance from the sensor face to the tank bottom, in cm.
- **Sensor offset** (optional): gap between the sensor and the "full" water
  level, if the tank can't be filled right up to the sensor.

The HC-SR04 cannot measure closer than about 2–3 cm.

## Soil sensor calibration

Raw readings differ between sensors, so calibrate from the dashboard:

1. Hold the probe in dry air → press **Set dry**.
2. Put the probe in a glass of water (up to the line) → press **Set wet**.

## LoRa module — Ebyte E220-900T22D (when it arrives)

| E220 pin | Nano pin | Notes |
|---|---|---|
| M0 | **D6** | Firmware switches modes |
| M1 | **D7** | Firmware switches modes |
| RXD | **D5** | Nano TX → module RX |
| TXD | **D4** | Module TX → Nano RX |
| AUX | — | Not used |
| VCC | 5V | |
| GND | GND | |

At boot the firmware sets every module to the same channel (866.125 MHz, inside
India's 865–867 MHz licence-free band) and air rate, so no separate
configuration tool is needed.

Screw on the antenna **before** powering the module.
Then set `LINK_LORA` to `1` in `config.h` and flash again.

The receiver (the Nano plugged into the laptop) uses the same E220 wiring.
