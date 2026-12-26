# Firmware

| Sketch | Board | Purpose |
|---|---|---|
| `node/` | Arduino Nano | Field node: sensors, pump relay, NMP protocol |
| `receiver/` | Arduino Nano + E220 | LoRa ↔ USB bridge plugged into the gateway |
| `linktest_tx/` | Nano + E220 | Radio test: sends `MSG,<n>` every 2 s (no protocol, no sensors) |
| `linktest_rx/` | Nano + E220 | Radio test: prints each `MSG` with a received/missed count |

Wiring: [docs/wiring.md](../docs/wiring.md). Protocol: [docs/protocol.md](../docs/protocol.md).

## Libraries

```powershell
arduino-cli core install arduino:avr
arduino-cli lib install "DHT sensor library" "Adafruit Unified Sensor"
```

## Build and flash

The project's Nano has the new bootloader (`cpu=atmega328`, 115200 baud).
If upload fails with `not in sync` on another Nano, try the old bootloader:
`cpu=atmega328old`. Also make sure the gateway is stopped: it holds the COM
port open while running.

```powershell
arduino-cli board list
```

```powershell
arduino-cli compile --upload -p COM7 --fqbn arduino:avr:nano:cpu=atmega328 firmware/node
```

Close the gateway (or any serial monitor) before uploading: only one program
can use the COM port at a time.

## Which board is it?

Set `NODE_BOARD` at the top of `firmware/node/config.h` before each flash:

| `NODE_BOARD` | Node ID | Job |
|---|---|---|
| 0 | N01 | All-in-one demo node (default) |
| 1 | N01 | Soil node of zone 1: soil, DHT11, battery |
| 2 | N02 | Soil node of zone 2: soil, battery |
| 3 | N03 | Soil node of zone 3, for wireless tests: soil, battery |
| 4 | W01 | Water node: tank and two pumps |

A Nano that was used before keeps its saved report interval; change it on the
dashboard's node page. Boards 1 to 4 are compiled and simulated, not yet
tested on hardware.

Load the program **before** wiring a new E220 to the Nano, so the radio never
sees 5 V from an old program (see the wiring guide, Signal levels).

Setting up a new node:

1. After the first flash of a new E220, unplug the node and plug it in again: the
   radio may pass on no packets until then (seen on the receiver).
2. Set the reused N01 to report every 20 s. It keeps the demo's fast setting
   otherwise, which crowds the channel the nodes share.
3. Enter W01's tank height. Dry-run protection is off until it is set.
4. For the zone 3 wireless test, keep Demo mode **off**: it replaces the real
   soil readings.

In the dashboard, register W01 in zone 1 (its pump 1 then waters zone 1). In
Settings, Zones: set zone 2 to "W01, pump 2" and zone 3 to "No watering, only
measure".

## Sleep mode (soil nodes, from 2.2.0)

The report interval on the dashboard's node page chooses the mode:

| Report every | Mode | Use |
|---|---|---|
| under 60 s | Fast: always awake | Demo, setup, range tests |
| 60 s or more | Sleep: chip and radio sleep between reports | Field, on battery |

Use 60 s where a pump waters the zone: the pump follows the last report, so with
300 s it can run up to 5 minutes too long. Longer intervals suit zones that are
only measured.

A new interval reaches a sleeping node just after its next report. The water
node (board 4) and the demo node (board 0) never sleep.

Tested on 25 Dec 2026 on N01 with a test build (sleep from 20 s, awake for 5 s
after boot): reports every 20.1-20.2 s while sleeping, no answer to a `PING`
during sleep, and a setting sent during sleep was taken after the next report
(12 s later). Current use, long intervals, the soil-node boards (1 to 3) and a
long run are not tested yet. A power bank may switch off while the node sleeps.

2.2.1 (loaded on N01) also fixes the first message after power-on: the E220
swallowed its first 9 bytes, so the gateway never got the `HELLO`. Now 4 of 4
restarts delivered it. The soil probe was not connected in these tests, so
their soil values mean nothing.

## Switching the node to LoRa

1. Wire the E220 to the node and to the receiver Nano (see the wiring guide).
2. Set `LINK_LORA` to `1` in `firmware/node/config.h` and flash the node.
3. Flash the receiver:

```powershell
arduino-cli compile --upload -p COM6 --fqbn arduino:avr:nano:cpu=atmega328 firmware/receiver
```

   A new E220 on the receiver needs its settings written once (channel,
   2.4 kbps, 22 dBm and the RSSI byte that gives the signal strength of
   every packet): flash with `RECEIVER_CONFIGURE 1`, wait for
   `# E220 configured`, flash again with `0`, then **unplug the receiver
   and plug it back in**. Until that power restart the module passes on
   no packets at all (seen again on 10 Dec 2026).
4. In the dashboard, Settings → Node link → pick the receiver's COM port.
   The Network page then shows each node's signal in dBm.

Use a CH340 Nano as the receiver (see the wiring guide). COM numbers belong
to the USB chip: a CH340 gets its number from the laptop's USB socket, so
the receiver can show up as a different COM port in another socket. Check
with `arduino-cli board list` and set the same port in the dashboard.

## Testing the radio link

Without the gateway, flash `linktest_tx` on one board and `linktest_rx` on
the other, and watch the receiver:

```powershell
arduino-cli monitor -p COM9 -c baudrate=9600
```

With the gateway stopped, `gateway/tools/lora_cmd_test.py` sends settings
commands to a node through the receiver and reports how many were confirmed
(and on the first try). For long tests with the gateway running,
`gateway/tools/stability_report.py` reports delivery per hour and outages
from the database. Results so far: [docs/lora-range-test.md](../docs/lora-range-test.md).

`e220.h` exists in both sketch folders (Arduino sketches can't share files);
keep the two copies identical.

## Checking a node by hand

```powershell
arduino-cli monitor -p COM7 -c baudrate=9600
```

You should see a `$HELLO` frame and then a `$TEL` frame every 5 seconds.
