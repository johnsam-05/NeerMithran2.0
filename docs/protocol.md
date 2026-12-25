# NeerMithran Link Protocol (NMP) v1

A small, human-readable, line-based protocol between field nodes and the
gateway. The same frames travel over a USB serial cable or a transparent LoRa
link (Ebyte E220 UART modules), so the transport can change without touching
node or gateway logic.

## Frame format

```
$<TYPE>,<NODE>,<SEQ>[,<KEY>=<VALUE>]...*<CK>\n
```

| Part | Rule |
|---|---|
| `$` | Start of frame. Anything on a line before `$` is ignored. |
| `TYPE` | Message type, uppercase letters (see below). |
| `NODE` | Node ID, 1–8 chars from `A-Z 0-9 -`, e.g. `N01`. Frames from the gateway carry the **destination** node ID; `*` addresses every node. |
| `SEQ` | Sender's sequence number, 0–65535, wraps around. |
| `KEY=VALUE` | Fields. Keys are uppercase letters/digits. Values must not contain `$ * , =` or newlines. |
| `CK` | Two uppercase hex digits: XOR of every byte between `$` and `*` (exclusive). |

Maximum frame length is **120 bytes** including the newline, which fits in a
single E220 sub-packet.

Lines that do not start with `$` (for example `# debug text`) are treated as
logs, not frames. Frames with a bad checksum are dropped.

Example:

```
$TEL,N01,42,SR=612,T=31.4,H=58.0,D=7.2,P=0,F=0,UP=3600*3C
```

## Node → gateway

### `HELLO` — sent once at boot and in reply to `PING`

| Key | Meaning |
|---|---|
| `FW` | Firmware version, e.g. `2.0.0` |
| `CAP` | Capabilities joined by `+`: `SOIL`, `DHT`, `TANK`, `PUMP`, `PUMP2` (a second pump), `BAT` (battery), `SLP` (can sleep) |
| `INT` | Report interval in seconds |
| `DRY` | Tank-dry cut-off distance in cm stored on the node (`0` = disabled) |

### `TEL` — telemetry, every `INT` seconds and immediately after a pump change

| Key | Meaning |
|---|---|
| `SR` | Soil moisture raw ADC value (0–1023). The gateway converts it to % using the per-node calibration set on the dashboard. |
| `T` | Air temperature, °C |
| `H` | Relative humidity, % |
| `D` | Ultrasonic distance from sensor to water surface, cm. The gateway converts it to tank % using the tank height set on the dashboard. |
| `P` | Pump 1 relay state, `0` / `1` |
| `P2` | Pump 2 relay state, `0` / `1` (only nodes with two pumps) |
| `BV` | Battery voltage, V (only battery nodes). The gateway converts it to an approximate %. |
| `F` | Fault bitmask (below) |
| `UP` | Uptime, seconds |

A sensor the node does not have, or a failed reading, is sent as `NA`.

Fault bits:

| Bit | Value | Meaning |
|---|---|---|
| 0 | 1 | DHT11 read failed |
| 1 | 2 | Ultrasonic echo timeout |
| 2 | 4 | Pump stopped: tank dry cut-off |
| 3 | 8 | Pump stopped: maximum continuous run time (30 min) reached |

### `ACK` — reply to every `CMD`, `CFG` and `PING`

| Key | Meaning |
|---|---|
| `REF` | The `SEQ` of the gateway frame being acknowledged |
| `OK` | `1` accepted, `0` rejected |
| `ERR` | Reason when rejected: `DRY` (tank dry), `CAP` (no such capability), `ARG` (bad argument) |

## Gateway → node

### `CMD` — pump control

| Key | Meaning |
|---|---|
| `PUMP` | Pump 1: `1` on, `0` off |
| `PUMP2` | Pump 2: `1` on, `0` off. One command switches one pump. |
| `DUR` | Required to switch on: run time in seconds (1–900) |

The second pump has its own key, not a pump number next to `PUMP`: a node with
older firmware then refuses the command (`ARG`) and never runs the wrong pump.

`PUMP=1` is a **lease**: the node turns the pump off by itself when `DUR`
expires. The gateway renews the lease while it still wants water. If the
gateway crashes or the radio link drops, the pump stops on its own.

### `CFG` — persistent node settings (stored in EEPROM)

| Key | Meaning |
|---|---|
| `INT` | Report interval, seconds (2–3600) |
| `DRY` | Tank-dry cut-off distance in cm. The node refuses or stops the pump when the measured distance is larger. `0` disables it. |

### `PING` — the node answers with `HELLO`

## Reliability

- `HELLO` can be lost too. When a node reports without the gateway knowing its
  capabilities, the gateway sends it a `PING` (at most every 30 s).
- Each soil node adds its own extra time to every report interval (node 1:
  1.9 s, node 2: 3.0 s, node 3: 4.1 s, plus 0–0.2 s at random), so two nodes that
  collide once do not collide again the next time. Calculated for 2 soil nodes at
  20 s and a water node at 15 s: 3 reports lost in a row went from about 10 times
  a day (random 0–3 s, until firmware 2.2.1) to none. The water node keeps exact
  time, because the gateway plans its commands around the node's reports.
- The gateway sends one command at a time, also to different nodes: while the
  receiver sends, it cannot hear an answer. It also measures how often each node
  really reports, and does not send just before any node's report is due (it
  waits at most 4 s for such a quiet moment).
- After a node has refused to start a pump (tank dry), the gateway waits 30 s
  before the next try; after no answer at all, 10 s. Stopping a pump never waits.
- A node with `SLP` sleeps between its reports when `INT` is 60 or more, radio
  included. It listens for 3 s from the start of each report (about 2 s
  after the gateway has it), for 15 s after any frame for
  it, and for the first minute after power-on. The gateway holds `CFG` and
  `PING` for such a node until just after its next report.
- Telemetry is fire-and-forget; a lost reading is replaced by the next one.
- `CMD` and `CFG` must be acknowledged. The gateway waits 1.5 s for an `ACK`
  over a cable (3 s over LoRa) and retries up to 3 times before raising an alert on the dashboard.
- A node treats a repeated `SEQ` from the gateway as a retry: it acknowledges
  again but does not apply the command twice.

## Node-side safety (works even without the gateway)

Each pump has its own lease and run time; a dry tank stops both.

1. Pump lease expiry (above).
2. A single lease is at most 15 minutes, and the pump never runs more than
   30 minutes continuously, even if the gateway keeps renewing the lease
   (fault bit 8).
3. Tank-dry cut-off using the stored `DRY` distance.
