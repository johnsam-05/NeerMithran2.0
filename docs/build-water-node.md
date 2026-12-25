# Build the water node, step by step

For the parts of buying step 2: 1 Nano (CH340, USB-C), 1 E220-900T22D radio,
1 antenna, 1 two-channel relay board, 2 small pumps, 2 pipes. Also needed: the
ultrasonic sensor from node 1, two phone chargers (5 V) and an old USB cable to cut.
Time: about 2 hours. Build it after soil node 2 works.

> Tested with simulated nodes only. This build is its first real test.

**Rules**

1. Load the program **before** you connect the radio. Antenna **before** power.
2. Change wires only with **all** power out.
3. The pumps stay disconnected until step 5 is passed.
4. Pumps run only **under water**. Keep the Nano, relay and chargers away from
   the water and higher than the tank.

## Step 1. Load the program (Nano alone)

Find the port with `arduino-cli board list`, change `COM9` to it:

```powershell
arduino-cli compile --upload -p COM9 --fqbn arduino:avr:nano:cpu=atmega328 --build-property "compiler.cpp.extra_flags=-DNODE_BOARD=4" firmware/node
```

If it says `not in sync`, write `atmega328old` in place of `atmega328`. Then
`arduino-cli monitor -p COM9 -c baudrate=9600` must show
`# NeerMithran node W01 v2.2.2 ready`. (`E220 did not answer` is right: no radio yet.)

## Step 2. Node 1 becomes a plain soil node

Do this first: the water node needs the ultrasonic sensor of node 1, and the old
all-in-one program of node 1 can disturb the reports of the water node. Unplug
node 1, take off its relay and its ultrasonic sensor, and connect its **A6 to GND** (no battery
yet). Then load board 1 on it:

```powershell
arduino-cli compile --upload -p COM10 --fqbn arduino:avr:nano:cpu=atmega328 --build-property "compiler.cpp.extra_flags=-DNODE_BOARD=1" firmware/node
```

On its node page set the report time to 20 s for a demo, or 60 s to sleep between reports.

## Step 3. Wire radio, tank sensor and relay (no pumps)

| From | To |
|---|---|
| Radio M0 / M1 | Nano D6 / D7 |
| Radio RXD / TXD | Nano D5 / D4 |
| Radio VCC / GND | Nano 5V / GND |
| Ultrasonic VCC / GND | Nano 5V / GND |
| Ultrasonic TRIG / ECHO | Nano D9 / D10 |
| Relay board VCC / GND | Nano 5V / GND |
| Relay board IN1 | Nano D8 (pump 1, zone 1) |
| Relay board IN2 | Nano D11 (pump 2, zone 2) |

Leave the small jumper on the relay board as it is. Screw on the antenna.

## Step 4. First test, still without pumps

1. Plug in the USB cable, wait 10 seconds, unplug, plug in again.
2. Both relay lights must be **off** after the start. A short click at the start is
   not dangerous now; tell Claude about it, because with a pump it would mean a
   short run at every start (10 kΩ resistors from IN1 and IN2 to 5V stop it).
3. Dashboard, **Nodes** page: open W01, choose Zone 1, report every `15` seconds.
4. Enter the **tank height**: from the face of the sensor to the bottom of the
   tank, in cm. Minimum level 10 %. Save. **Without the tank height there is no
   protection against running dry.**
5. Hold your hand at 10 cm and at 30 cm in front of the sensor: the distance on
   the page must follow.

## Step 5. Relays, still without pumps

1. **Settings → Zones:** zone 1 "Watered by" → Water node, pump 1. Zone 2 →
   Water node, pump 2. Set both zones to **Manual** on the overview.
2. Hold the sensor so that the tank shows more than 10 %.
3. Press **2 min** in zone 1: relay 1 clicks and its light goes on. Press Stop:
   it goes off. The same for zone 2 and relay 2.
4. If a relay is on when the dashboard says off, stop here. Tell Claude: the
   setting `RELAY_ACTIVE_HIGH` in `firmware/node/config.h` must be turned round.
5. Press **2 min** and stop the gateway (Ctrl+C). The relay must switch off by itself
   within 60 seconds. This is the most important safety test. Start the gateway again.

A timed run always gives the zone back to **Auto** at its end. Set it to Manual
again if you don't want automatic watering yet.

## Step 6. Pumps

The Nano keeps its own USB power. The pumps get the second charger, so a pump
can never disturb the Nano.

Cut the old USB cable. Its red wire is +, the black wire is −; tape the other
wires off one by one. Check + and − with a multimeter if you can: cheap cables
sometimes use other colours.

| From | To |
|---|---|
| Charger + (red) | relay COM1 and COM2 |
| Relay NO1 | pump 1, red wire |
| Relay NO2 | pump 2, red wire |
| Pump 1 and pump 2, black wires | charger − (black) |

Use **NO**, not NC: then a pump is off when the relay has no power.

1. Push a pipe on each pump (warm the pipe end in hot water). Put both pumps
   completely under water. Keep the pipe ends **above** the water level of the
   tank, or water keeps flowing after the pump stops.
2. Fix the ultrasonic sensor above the water, looking straight down, at least
   3 cm above the highest water level.
3. Press **2 min** for zone 1, then for zone 2: water must come from the right pipe.
4. **Dry test:** while pump 1 runs, hold a flat board under the sensor so that the
   distance is *longer* than the empty level (or lift the sensor). The pump must
   stop within a few seconds and must not start again.

If water comes from the wrong pipe, swap the wires on IN1 and IN2.

## Step 7. All three nodes

With the gateway stopped, test the pairs. Each takes about 13 minutes and never
switches a pump:

```powershell
gateway\.venv\Scripts\python.exe gateway\tools\two_node_test.py --nodes N01 W01
```

```powershell
gateway\.venv\Scripts\python.exe gateway\tools\two_node_test.py --nodes N02 W01
```

Then start the gateway, set both zones to Auto with the probes in soil, and stay
with it for the first full watering.

## If it fails

| What you see | What to do |
|---|---|
| `E220 did not answer` with the radio connected | Unplug. Check RXD–D5, TXD–D4, M0–D6, M1–D7, VCC, GND |
| W01 never shows on the dashboard | Plug W01 out and in, then the receiver out and in. Check the antenna |
| Tank shows "—" | TRIG–D9, ECHO–D10, 5V, GND. The sensor must look straight at the water |
| "No tank level — not irrigating" | The same. Automatic watering waits for the sensor on purpose |
| "Tank at …% — pump blocked" | Fill the tank, or the tank height is wrong |
| Relay light on, but no click | The relay board gets too little power: check VCC and GND |
| Relay clicks, pump does not run | COM and NO (not NC), charger plugged in, pump wires |
| The Nano restarts when a pump starts | The pumps must be on their own charger, not on the Nano |
| Water runs on after the pump stops | The pipe end is lower than the tank's water: lift it |
| Anything gets hot or smells | Pull out both chargers at once and tell Claude |
