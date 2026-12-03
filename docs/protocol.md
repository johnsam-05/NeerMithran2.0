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
| `CAP` | Capabilities joined by `+`: `SOIL`, `DHT`, `TANK`, `PUMP` |
| `INT` | Report interval in seconds |
| `DRY` | Tank-dry cut-off distance in cm stored on the node (`0` = disabled) |

### `TEL` — telemetry, every `INT` seconds and immediately after a pump change

| Key | Meaning |
|---|---|
| `SR` | Soil moisture raw ADC value (0–1023). The gateway converts it to % using the per-node calibration set on the dashboard. |
| `T` | Air temperature, °C |
| `H` | Relative humidity, % |
| `D` | Ultrasonic distance from sensor to water surface, cm. The gateway converts it to tank % using the tank height set on the dashboard. |
| `P` | Pump relay state, `0` / `1` |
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
| `PUMP` | `1` on, `0` off |
| `DUR` | Required with `PUMP=1`: run time in seconds (1–900) |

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

- Telemetry is fire-and-forget; a lost reading is replaced by the next one.
- `CMD` and `CFG` must be acknowledged. The gateway waits 1.5 s for an `ACK`
  and retries up to 3 times before raising an alert on the dashboard.
- A node treats a repeated `SEQ` from the gateway as a retry: it acknowledges
  again but does not apply the command twice.

## Node-side safety (works even without the gateway)

1. Pump lease expiry (above).
2. A single lease is at most 15 minutes, and the pump never runs more than
   30 minutes continuously, even if the gateway keeps renewing the lease
   (fault bit 8).
3. Tank-dry cut-off using the stored `DRY` distance.
