# Firmware

| Sketch | Board | Purpose |
|---|---|---|
| `node/` | Arduino Nano | Field node: sensors, pump relay, NMP protocol |

Wiring: [docs/wiring.md](../docs/wiring.md). Protocol: [docs/protocol.md](../docs/protocol.md).

## Libraries

```powershell
arduino-cli core install arduino:avr
arduino-cli lib install "DHT sensor library" "Adafruit Unified Sensor"
```

## Build and flash

Most clone Nanos use the old bootloader (`cpu=atmega328old`). If upload fails
with `not in sync`, try `cpu=atmega328` instead.

```powershell
arduino-cli board list
```

```powershell
arduino-cli compile --upload -p COM5 --fqbn arduino:avr:nano:cpu=atmega328old firmware/node
```

Close the gateway (or any serial monitor) before uploading: only one program
can use the COM port at a time.

## Checking a node by hand

```powershell
arduino-cli monitor -p COM5 -c baudrate=9600
```

You should see a `$HELLO` frame and then a `$TEL` frame every 5 seconds.
