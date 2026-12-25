# Build soil node 2, step by step

For the parts of buying step 1: 1 Nano (CH340, USB-C), 1 E220-900T22D radio,
1 antenna, 1 soil sensor with its small board. No resistors are needed.
Time: about 1 hour.

> The program of this node is tested with simulated nodes only. This build is
> its first real test. Tell Claude each result, good or bad.

**Three rules that protect the radio**

1. Load the program **before** you connect the radio.
2. Screw on the antenna **before** you give power.
3. Change wires only when the USB cable is **out**.

## Step 1. Load the program (Nano alone, no wires on it)

1. Plug the new Nano into the laptop. Leave the receiver plugged in.
2. See which port is new:

```powershell
arduino-cli board list
```

3. Go to the project folder and load the program. Change `COM9` to your port:

```powershell
arduino-cli compile --upload -p COM9 --fqbn arduino:avr:nano:cpu=atmega328 --build-property "compiler.cpp.extra_flags=-DNODE_BOARD=2" firmware/node
```

If it says `not in sync`, the Nano has the older loader. Use this:

```powershell
arduino-cli compile --upload -p COM9 --fqbn arduino:avr:nano:cpu=atmega328old --build-property "compiler.cpp.extra_flags=-DNODE_BOARD=2" firmware/node
```

`NODE_BOARD=2` makes this Nano "N02". Do not leave it out: without it the Nano
becomes a second N01 and the two nodes disturb each other.

4. Check it:

```powershell
arduino-cli monitor -p COM9 -c baudrate=9600
```

After about 10 seconds you must see `# E220 did not answer - check wiring` (right: there is
no radio yet) and `# NeerMithran node N02 v2.2.2 ready`. Press Ctrl+C.

## Step 2. Wire it (USB cable out)

| From | To Nano pin |
|---|---|
| Radio M0 | D6 |
| Radio M1 | D7 |
| Radio RXD | D5 |
| Radio TXD | D4 |
| Radio AUX | leave free |
| Radio VCC | 5V |
| Radio GND | GND |
| Soil board VCC | 5V |
| Soil board GND | GND |
| Soil board A0 | A3 |
| Soil board D0 | leave free |
| Nano A6 | GND (a short wire, see below) |

- The probe (the fork) goes to the two-pin side of the small soil board. Either way round.
- **A6 to GND:** there is no battery yet. Without this wire the dashboard would
  show an invented battery level. Take it off when the battery parts come.
- RXD goes to D5 and TXD goes to D4. Mixing up these two is the most common mistake.
- Push M0 and M1 in firmly. A loose M0 made most commands fail on 7 Dec.

Now screw on the antenna and look over every wire once more.

## Step 3. First test

1. Plug in the USB cable, wait 10 seconds, unplug it, plug it in again. (A new
   radio may pass nothing on until it has been switched off once after its setup.)
2. Open the monitor again as in step 1. You must see
   `# NeerMithran node N02 v2.2.2 ready` and **no** line about the E220. Press Ctrl+C.
3. Start the gateway if it is not running: `.\start.ps1`
4. On the dashboard: **Settings → Zones → Add a zone**: ID `Z2`, name `Zone 2`.
   Set "Watered by" to **No watering, only measure** and save.
5. **Nodes** page: "N02" appears within a minute. Click it, choose Zone 2,
   report every `20` seconds, save.
6. Set the soil sensor: hold the probe in dry air, wait for 3 reports, press
   **Set dry**. Put the fork (not the small board!) in a glass of water, wait
   for 3 reports, press **Set wet**.

**It works when:** N02 is online, the soil value goes up in water and down in
air, and the Network page shows its signal in dBm.

## Step 4. Both nodes together (one command)

Node 1 and node 2 must be on. Stop the gateway first (Ctrl+C in its window).
From the project folder:

```powershell
gateway\.venv\Scripts\python.exe gateway\tools\two_node_test.py
```

It takes about 13 minutes and ends with PASS or FAIL and the reason. It never
switches a pump. The result is saved in `data/two-node-test/`. Then start the
gateway again.

## If it fails

| What you see | What to do |
|---|---|
| The port is not in the list | Try another USB cable (some only charge) and another socket |
| `access denied` or `port busy` | Another program uses the port. Close the monitor; check that you typed the new Nano's port |
| `not in sync` | Use the `atmega328old` command in step 1 |
| `E220 did not answer` with the radio connected | Unplug. Check RXD–D5 and TXD–D4, M0–D6, M1–D7, VCC and GND |
| "ready" is there, but N02 never shows on the dashboard | Unplug and plug in N02 again. Then the antenna. Then unplug and plug in the receiver |
| N02 shows readings, but settings are not taken | The wire D5–RXD, or M0/M1 loose |
| The receiver is "not connected" | It has another COM number in another socket: Settings → Node link → pick it |
| Soil always at one value | The fork is not connected to the small board, or A0 is not on A3 |
| N01 "restarted" again and again, strange values | Two Nanos have the name N01: load step 1 again on the new one |
| Anything gets hot or smells | Pull out the USB cable at once and tell Claude |

Still stuck: send Claude a photo of the wires and the text from the monitor.
