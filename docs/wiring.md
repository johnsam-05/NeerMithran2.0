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

## Separate soil and water nodes (planned hardware, not tested yet)

The radio is wired the same way on every node (see below).

**Soil nodes** (`NODE_BOARD` 1 to 3): soil sensor on A3, DHT11 on D3 (node 1
only), and the battery level on A6:

```
 Battery (+) ──[100k]──┬──[100k]── GND
                       ├── A6
                       └──[100 nF]── GND
```

While no battery is connected, run a wire from A6 to GND: an open pin would
report an invented battery level.

Never connect more than one cell's voltage (4.2 V) here: cells only in parallel.

**Water node** (`NODE_BOARD` 4): ultrasonic sensor on D9 and D10, relay input 1
(pump 1, zone 1) on **D8**, relay input 2 (pump 2, zone 2) on **D11**. The
2-channel relay board switches on when its input is LOW. Put a 10 kΩ resistor
from each input to 5V, so the pumps stay off while the Nano starts (without the
resistor a pump may twitch at power-on). The pumps get their own 5 V charger, so
a starting pump cannot restart the Nano; the pump current goes through the relay
contacts, never through the Nano.

Step-by-step guides: [soil node 2](build-soil-node-2.md),
[water node](build-water-node.md).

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

## LoRa module — Ebyte E220-900T22D

Same wiring on the field node and on the receiver:

| E220 pin | Nano pin | Notes |
|---|---|---|
| M0 | **D6** | Mode select, must be held LOW in normal use |
| M1 | **D7** | Mode select, must be held LOW in normal use |
| RXD | **D5** | Nano TX → module RX |
| TXD | **D4** | Module TX → Nano RX |
| AUX | — | Not used |
| VCC | 5V | |
| GND | GND | |

Screw on the antenna **before** powering the module, and keep it vertical.

### Signal levels

The E220's signal pins are 3.3 V. The recommended wiring puts a divider on
each Nano → module line (RXD, M0, M1): Nano pin → 1 kΩ → module pin, and
2 kΩ from the module pin to GND. TXD goes straight to D4.

The prototype runs **without** the dividers (no resistors at hand). Firmware
up to 2.1.0 drove the module's pins with 5 V, which its manual says may burn
it. From 2.1.1 the firmware never drives them high: it pulls a pin down or
lets go of it, and the module's own pull-up makes the 3.3 V level (see
`e220.h`). **Do not connect a new module without dividers to a Nano that runs
older firmware or a `linktest` sketch.** Tested on
the receiver and node N01 on 25 Dec 2026: the radio answers its settings check
at boot and 12 of 12 commands were confirmed.

The PCB has the dividers. There, set `E220_HAS_DIVIDERS` to `1` in both copies
of `e220.h`: the pull-ups are too weak to work against a divider.

### M0 / M1 must be firmly connected

With M0 floating high and M1 low the module is in **WOR-transmit** mode: it
puts a 2-second wake-up preamble in front of every packet. Everything still
"works", but replies take 3.3 s instead of ~1 s and most commands from the
gateway fail, because the node's radio is busy transmitting most of the
time. That is exactly what a loose M0 jumper did on 7 Dec 2026. On the PCB,
route M0/M1 so a loose wire cannot happen (or add pull-downs).

### Which Nano is the receiver

Use a Nano with a **CH340** USB chip as the receiver (the one plugged into
the gateway). A Nano with a clone FTDI chip failed there on Windows (FTDI
driver 2.12.36): replayed old text, write timeouts and a port that only a
reboot freed. A field node never uses its USB chip, so the FTDI Nano is fine
in the field.

### Module settings

The node checks the module's settings at every boot and writes them if they
differ: channel 16 = 866.125 MHz (inside India's 865–867 MHz licence-free
band), 2.4 kbps air rate, 22 dBm, transparent mode. The settings are kept in
the module's own flash. The receiver leaves them alone in normal use (see
`RECEIVER_CONFIGURE` in `firmware/receiver/receiver.ino`); to prepare a new
receiver module, flash the receiver once with `RECEIVER_CONFIGURE 1`, or
flash the node sketch on it once.

Then set `LINK_LORA` to `1` in the node's `config.h` and flash again.
