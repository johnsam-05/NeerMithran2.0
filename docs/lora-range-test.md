# LoRa link test — 6 Dec 2026

First over-the-air test of the two Ebyte E220-900T22D modules.

## Setup
- Sender: Node A (Arduino Nano) running `firmware/linktest_tx`, powered from a
  power bank, sending `MSG,<n>` every ~2.05 s.
- Receiver: Node B (Arduino Nano) running `firmware/linktest_rx`, on the
  laptop's USB.
- Radio: 866.125 MHz (channel 16), air data rate 2.4 kbps, 22 dBm,
  transparent mode, stock antennas.
- Wiring: signal lines connected directly, without the 1 kΩ / 2 kΩ dividers
  (no resistors available; they will go on the PCB).
- Delivery is counted from gaps in `<n>`; each test ran 2 minutes.

## Results

| Distance | Time (IST) | Received | Missed | Delivery |
|---|---|---|---|---|
| Same desk | 23:23–23:27 | 121 / 121 | 0 | 100 % |
| 5 m | 23:27:16–23:29:16 | 59 / 59 | 0 | 100 % |
| 15 ft (≈ 4.6 m) | 23:35:15–23:37:15 | 60 / 60 | 0 | 100 % |
| 30 m | 23:41:20–23:43:20 | 59 / 59 | 0 | 100 % |

Obstacles between the nodes at each distance: not recorded yet.

## Notes
- An earlier attempt was interrupted three times when the power bank
  switched off (the node restarted at `MSG,0`); those runs are not counted.
- Longer range outdoors: see the street walk below.

## Street walk — 10 Dec 2026, 09:25–09:41

Real telemetry (N01, one report every 5 s) while walking away from the
receiver at home with the node in hand, antenna outside the bag. Settings as
above: 866.125 MHz, 2.4 kbps air rate, 22 dBm, stock antennas.

| Measure | Result |
|---|---|
| Link lost at | **~100 m (328 ft) straight line** (user's measurement) |
| Last packet | 09:41:02 |
| First gaps (15–20 s) | from 09:31 |
| Longer gaps (45 s) | 09:36 and 09:39, the edge of the link |
| Delivered over the walk | 144 of ~183 = 79 % |

Earlier attempts the same week: 1.8 km (office, also from the roof) and
the walk home on 7 Dec gave no packets at all.

This is far below what the E220 is rated for (kilometres in open line of
sight). Likely reasons, not yet separated: the receiver antenna is indoors
and low, buildings and people block a street-level path, and the stock
antennas. Next test: the same walk with the receiver antenna at an upper
window or on the roof, to see how much height alone adds.

### Walk back — 10 Dec 2026, evening

Same node and settings, walking from the office back towards home. The first
packet arrived at 20:22:01, at about **100 m** from the receiver (user's
measurement) — the same distance at which the link was lost in the morning.
From then until 20:48:50: 314 of ~323 reports received (97 %), with gaps
of 10–20 s only in the first two minutes.

So the link edge is about 100 m in both directions on this street with the
receiver indoors.

## Park walk with signal strength — 12 Dec 2026, 17:54–18:15

Receiver on a park bench (low, beside the laptop), both antennas vertical.
Node A powered from a phone over an OTG cable and carried away through the
trees. First test with RSSI recorded for every packet.

| Time | Packets per minute (of 12) | Signal |
|---|---|---|
| 17:54–18:01, walking out | 8–12 | -59 → -106 dBm |
| 18:02–18:09, at the edge | 0–7 | -104 to -107 dBm |
| 18:10–18:12, walking back | 11–12 | -107 → -71 dBm |
| 18:13–18:15, beside the receiver | 0–6 | -51 to -57 dBm, then silent |

- Edge at about 100 m (335 ft on the map), the same as the street walk.
- No packet weaker than -107 dBm was ever decoded, although the module
  should hear well below that at 2.4 kbps. Noise near the receiver (laptop,
  USB) or the low antenna height likely costs 15-20 dB.
- The silences at 18:13 and 18:15 happened at very strong signal, so they
  were not range: the node lost power or reset (phone OTG). The gateway now
  logs a warning when a node restarts, to tell the two apart next time.

Next: receiver raised 2-3 m on a USB extension away from the laptop; node on
a power bank with a low-current mode.

### Straight line — 12 Dec 2026, 18:32–18:50

Same receiver setup as the park walk (receiver on a 10 cm USB cable beside
the laptop), Node A again powered from the phone over OTG, walking out in a
straight line from the receiver.

| Time | Packets per minute (of 12) | Signal |
|---|---|---|
| 18:32–18:34, near the receiver | 11–12 | -48 to -88 dBm |
| 18:35–18:40, walking out to the edge | 2–9 | down to -107 dBm |
| 18:41–18:42 | 0 | — |
| 18:43–18:44, at the edge | 2–4 | -105 to -107 dBm |
| 18:45–18:50, walking back | 8–12 | -106 → -48 dBm |

- Edge at about 137 m (450 ft on the map), against about 100 m on the park
  walk: a clearer straight path gives about a third more range.
- The decode floor was again -107 dBm, so it does not depend on the route.
- The new restart warning fired at 18:43:08, in the middle of the 3-minute
  silence at the edge: part of that gap was the node losing power, not range.

## App test, three walks — 25 Dec 2026, 15:57–16:30

First test with the phone app: a GPS distance for every packet (GPS accuracy
about ±1-2 m, no gaps in the track). Node N01 sent a report every 5 s and was
carried out and back three times. Lost packets are counted from the sequence
numbers and placed evenly between the packets heard on each side. The receiver
was on a house terrace beside the laptop, in an area of scattered houses and
trees; the node was carried the same way on every walk. Heights above the ground
(user's estimate): receiver about 10 m, node 2.5 m.

| Distance | Heard / sent | Delivery | Average signal |
|---|---|---|---|
| 0–25 m | 41 / 43 | 95 % | -89 dBm |
| 25–50 m | 36 / 38 | 95 % | -99 dBm |
| 50–75 m | 50 / 65 | 77 % | -100 dBm |
| 75–100 m | 41 / 68 | 60 % | -101 dBm |
| 100–125 m | 39 / 61 | 64 % | -101 dBm |
| 125–150 m | 39 / 61 | 64 % | -102 dBm |
| 150–159 m | 9 / 58 | 16 % | -102 dBm |

- Farthest packet: 159 m, the farthest point walked. Total 255 of 394 (65 %).
- The walks differ a lot. At 125–150 m the third walk out got 19 of 19
  packets; the second walk out got 7 of 23. At 75–100 m the middle part of the
  second walk got only 12 of 32. The paths were different: see below.
- At 150–159 m delivery was low on every walk, so about 150 m was the edge.
- The sequence numbers never restarted: no gap came from a node power loss.
- The signal reading stays at -101 to -103 dBm from about 75 m on while
  delivery changes, so it cannot be used to predict the edge. It may be
  showing the noise level at the receiver (not tested).

**Houses in the way.** The packets were placed on a satellite photo, and a
packet counts as blocked if the straight line to the receiver crosses a house
outline:

| Distance | Clear line | House in the way |
|---|---|---|
| 50–75 m | 41 / 46 = 89 % | 9 / 18 = 50 % |
| 75–100 m | 38 / 52 = 73 % | 3 / 15 = 20 % |
| 100–125 m | 38 / 48 = 79 % | 1 / 15 = 7 % |
| 50–150 m together | 156 / 207 = 75 % | 13 / 48 = 27 % |

- Most of the outlines were drawn by eye from the photo (about ±3 m), and the
  photo is older than some houses, so "clear" can still hide a new house.
  Trees were not counted.
- Houses explain part of the gaps, not most: of the 86 packets lost at
  50–150 m, 35 had a house in the way and 51 did not. Most of those 51 were on
  the second walk, many at one spot about 125 m to the south-west.
- Beyond 150 m only 9 of 58 packets arrived although no house on the photo was
  in the way, so houses do not explain that limit.

## Two evening walks on open ground — 25 Dec 2026

Same app, node and settings as the afternoon, at two other places. One walk
out and back in a nearly straight line each time. Heights are the user's
estimates above the ground. Surroundings are read from a satellite photo that
may be old.

| | Evening 1, 19:18–19:26 | Evening 2, 19:47–20:22 |
|---|---|---|
| Place | open flat plots with roads | open dry ground, scattered bushes |
| Receiver height | 0.5 m | 2 m |
| Node height | 2.5 m | 2.5 m |
| Farthest point walked | 122 m | 406 m |
| Farthest packet | 122 m (limit not reached) | **401 m** |
| Heard / sent | 90 / 98 = 92 % | 335 / 417 = 80 % |

Evening 2 by distance, both directions together:

| Distance | Heard / sent | Delivery |
|---|---|---|
| 0–100 m | 86 / 86 | 100 % |
| 100–150 m | 42 / 44 | 95 % |
| 150–200 m | 42 / 47 | 89 % |
| 200–250 m | 42 / 44 | 95 % |
| 250–300 m | 38 / 50 | 76 % |
| 300–350 m | 23 / 34 | 68 % |
| 350–400 m | 61 / 81 | 75 % |
| 400–406 m | 1 / 31 | 3 % |

- 96 % (212 of 221) arrived within 250 m.
- At 406 m nothing was heard for about 2 minutes while the node kept sending
  (its sequence numbers ran on), so that was range and not a node fault.
- Evening 1: the antenna was tightened during the stop at about 104 m.
- Evening 2: seven packets in a row were lost at 244–255 m on the way out. The
  antenna was moved there and packets returned; the way back had no such gap.
  How it was moved is not recorded, so this is a hint and not proof.
- An attempt between the two walks is not counted: the node was silent.

### What the heights say

- **Height does not explain the short afternoon range.** The receiver was
  highest then (10 m) and the range was the shortest (159 m). Obstacles are the
  likelier reason: houses, trees, perhaps the terrace itself.
- Over flat ground, four times the receiver height should give about 12 dB more
  signal, or about twice the range. By that rule the 0.5 m receiver would have
  reached roughly 200 m. This is an estimate: that walk stopped at 122 m.
- Height changes the straight-line distance by under 0.2 m beyond 100 m, so
  the distances above need no correction.

### The signal is far weaker than it should be

Free-space signal for 22 dBm and simple 0 dBi antennas, against the readings
(height difference included):

| Horizontal distance | Expected | Evening 1 | Evening 2 |
|---|---|---|---|
| about 2–3 m | about -18 dBm | -52 to -73 dBm | -68 dBm (one packet) |
| about 10 m | about -29 dBm | -81 to -94 dBm | -78 to -85 dBm |

- That is roughly 35–65 dB missing even close to the receiver, with no building
  in the way. Height, houses and distance cannot explain it.
- Farther out the readings level off at about -106 dBm. That is probably the
  noise level, so they say little about the real signal there.
- Checked on photos the same night: both antennas have a centre pin and both
  radios have a centre hole, so the connector types match (SMA, not RP-SMA).
- Both antennas are marked "825". If that means 825 MHz, they are tuned a
  little below our 866 MHz, which would cost some signal but not this much.
- Still open, none tested yet: a bad contact or joint inside an antenna or
  socket, a damaged radio, or a reading that is not calibrated. The strongest
  reading in any test so far is -46 dBm, even with the units side by side.
- The E220-900T22D manual points the same way. It gives 5 km in clear open
  ground at 2.4 kbps with 5 dBi antennas 2.5 m high. Scaled to 2.2 dBi
  antennas and a 2 m receiver over flat ground, that is about 3.2 km. We got
  401 m, which is about 36 dB short.
- The manual confirms our settings and the reading: channel 16 = 866.125 MHz,
  2.4 kbps, 22 dBm, 5 V supply, signal = -(256 - byte) dBm.
- It also warns that 5 V on the signal pins may burn the module, and the
  prototype still runs without the resistor dividers. Damage is possible, not
  shown. The dividers should be fitted before more tests of new modules.
- The antenna sheet from the shop page (user) says 860–928 MHz, 2.2 dBi, SMA
  male, so the antennas suit 866 MHz. It does not explain the "825" marking.
- Next: check both antennas and connectors, then swap one part at a time at a
  fixed 3 m and compare the readings.

## Bench checks — 25 Dec 2026, 22:38–23:40

Both units indoors, about 3 m apart.

| Check | Result |
|---|---|
| Signal on the floor, before touching anything | -73 to -78 dBm |
| While Node A's antenna was wiggled | -91 to -63 dBm; about -62 dBm later |
| While the receiver's antenna was wiggled | -73 to -77 dBm |
| Node A on a power bank, 5 s reports, no sleep | 358 of 358 in 29.9 min, no restart, no switch-off |
| Commands to N01, before | the first 4 failed, 3 tries each |
| Commands to N01, after Node A was handled and restarted | 8 of 8, all on the first try, median 1.4 s |
| The same with receiver firmware 2.1.1 (no 5 V on the radio's RXD) | 8 of 8, all on the first try, median 1.4 s |
| The same with 2.1.1 on both units | 12 of 12, all on the first try, median 1.4 s |

- The jump while wiggling Node A's antenna suggests a loose contact there; it
  was not confirmed. The user chose not to look further into the range.
- While commands failed, reports still arrived, and the receiver's radio did
  go into sending (it missed 5 of 5 reports during timed bursts, 0 of 4
  without). So the fault was on Node A's receiving side. The user found a
  loose wire there and pushed it back in; commands worked again after that.
- Commands had last worked on 16 Dec, so **test a command, not only the
  reports, before every demo.**

## Commands over LoRa — 7 Dec 2026, 00:25

`gateway/tools/lora_cmd_test.py COM10 --interval 5`: settings commands
(CFG INT=5, no change on the node) sent one at a time to N01, both boards on
the same desk, after the half-duplex fixes (one command at a time, 3 s ACK
wait, sends avoid the node's next report, node takes in a command before
reporting).

| Measure | Result |
|---|---|
| Commands sent | 35 (run stopped by a USB write timeout on the receiver's port) |
| Confirmed | 34 / 35 = 97 % |
| Confirmed on the first try | 21 / 35 = 60 % |
| Confirm time, first try | ~1.0 s |
| Confirm time with retries | 4.5–10.3 s |

The first-try rate is still low; the cause is not found yet.

### Repeat with a CH340 receiver — 7 Dec 2026, ~00:50

The FTDI-based Nano used as receiver failed on USB writes (write timeouts,
then an invalid handle; FTDI driver 2.12.36 with what is most likely a clone
chip). The two Nanos swapped jobs: the CH340 Nano is now the receiver and the
FTDI Nano is the field node. Same test, 50 commands, same desk.

| Measure | Result |
|---|---|
| Confirmed | 50 / 50 = 100 % |
| Confirmed on the first try | 45 / 50 = 90 % (2 needed 2 sends, 3 needed 3) |
| Sends per command | 1.16 |
| Confirm time | median 1.4 s, max 9.3 s |
| Node reports heard during the test | 24 of ~31 expected |

While commands are sent back to back, some of the node's own reports are
lost: the receiver's radio cannot listen while it transmits a command.
In normal use commands are rare, so this matters little; it is a limit of a
single-channel half-duplex link.

### Field node on the power bank — 7 Dec 2026, ~01:00–01:10

With the field node moved to the power bank, replies took 3.3 s and most
commands failed (20 commands: 60 % confirmed, 25 % on the first try). The
node's E220 M0 wire had come loose in the board swap: with M0 floating high
and M1 low the module is in WOR-transmit mode, which puts a 2 s wake-up
preamble (REG3 WOR cycle) in front of every packet, so the node's radio was
busy most of the time. After re-seating M0, 30 commands:

| Measure | Result |
|---|---|
| Confirmed | 30 / 30 = 100 % |
| Confirmed on the first try | 28 / 30 = 93 % |
| Confirm time | median 1.4 s, max 5.7 s |

Lesson for the PCB: tie M0/M1 to GND through the board (or use pull-downs)
so a loose wire cannot change the radio mode.
