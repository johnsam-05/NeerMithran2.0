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
- Not tested yet: longer range (50 m+, outdoors), walls / buildings in
  between, and the real telemetry frames instead of test messages.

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
