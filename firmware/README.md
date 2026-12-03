# Firmware

| Sketch | Board | Purpose |
|---|---|---|
| `node/` | Arduino Nano | Field node: sensors, pump relay, NMP protocol |
| `receiver/` | Arduino Nano + E220 | LoRa ↔ USB bridge plugged into the gateway |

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

## Switching the node to LoRa

1. Wire the E220 to the node and to the receiver Nano (see the wiring guide).
2. Set `LINK_LORA` to `1` in `firmware/node/config.h` and flash the node.
3. Flash the receiver:

```powershell
arduino-cli compile --upload -p COM6 --fqbn arduino:avr:nano:cpu=atmega328 firmware/receiver
```

4. In the dashboard, Settings → Node link → pick the receiver's COM port.

`e220.h` exists in both sketch folders (Arduino sketches can't share files);
keep the two copies identical.

## Checking a node by hand

```powershell
arduino-cli monitor -p COM7 -c baudrate=9600
```

You should see a `$HELLO` frame and then a `$TEL` frame every 5 seconds.
