"""A virtual LoRa field for testing the real gateway without hardware.

It stands in for the receiver Nano and the field nodes: the gateway connects
to ``socket://127.0.0.1:9100`` instead of a COM port. The nodes follow the
firmware (reports, listening time, sleep, pump lease, dry cut-off, retries),
and share one radio channel: a message takes time in the air, two at once
destroy each other, and a node that sends or sleeps hears nothing.

These are simulated nodes. Results from here say something about the
software, never about the hardware.

    python tools/virtual_field.py            # N01, N02 (soil), W01 (2 pumps)
"""

from __future__ import annotations

import asyncio
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from neermithran import protocol  # noqa: E402
from neermithran.protocol import Frame, ProtocolError  # noqa: E402

GATEWAY = "gateway"


class Air:
    """The radio channel: half duplex, one sender at a time."""

    def __init__(self) -> None:
        self.on_air: list[dict] = []
        self.listeners: dict[str, object] = {}
        self.collisions = 0
        self.loss = 0.0            # share of every sender's messages that gets lost, 0..1
        self._fate: dict[str, list[bool]] = {}
        self.sent = 0
        self.trace: list[str] = []     # what happened to every message

    def _note(self, sender: str, line: str, result: str) -> None:
        self.trace.append(f"{time.strftime('%H:%M:%S')} {sender:8} {line.strip()[:34]:34} {result}")

    def _lost(self, sender: str) -> bool:
        """Of every 10 messages of a sender exactly ``loss`` * 10 get lost, in random order.

        With a free throw for each message a test sometimes lost six reports in a
        row and then failed, although the gateway did the right thing.
        """
        if not self.loss:
            self._fate.clear()
            return False
        fate = self._fate.setdefault(sender, [])
        if not fate:
            fate.extend(i < round(self.loss * 10) for i in range(10))
            random.shuffle(fate)
        return fate.pop()

    async def send(self, sender: str, line: str) -> None:
        me = {"from": sender, "ok": True}
        if self.on_air:
            self.collisions += 1
            me["ok"] = False
            for other in self.on_air:
                other["ok"] = False
        self.on_air.append(me)
        self.sent += 1
        # who can hear it: awake and not sending, from the start to the end
        ready = [name for name, l in self.listeners.items() if name != sender and l.can_hear()]
        try:
            await asyncio.sleep(0.2 + 0.004 * len(line))
        finally:
            self.on_air.remove(me)      # also when the sender loses power halfway
        if self._lost(sender) or not me["ok"]:
            self._note(sender, line, "lost by chance" if me["ok"] else "collision")
            return
        heard = [name for name in ready if self.listeners[name].can_hear()]
        self._note(sender, line, "heard by " + ", ".join(heard))
        for name in heard:
            self.listeners[name].hear(line)


class VirtualNode:
    LISTEN_S, AFTER_COMMAND_S, AFTER_BOOT_S, SLEEP_FROM_S = 3.0, 15.0, 60.0, 60

    def __init__(self, air: Air, node_id: str, caps: str, interval_s: int) -> None:
        self.air, self.id, self.caps = air, node_id, caps.split("+")
        self.interval_s, self.dry_cm = interval_s, 0         # kept without power (EEPROM)
        self.extra_s = {"N01": 1.9, "N02": 3.0, "N03": 4.1}.get(node_id, 0.0)      # as in config.h
        self.soil_pct, self.battery_v, self.distance_cm = 50.0, 3.9, 20.0
        self.pump = [False, False]
        self.pump_log: list[tuple[float, int, bool]] = []
        self.drop_next_hello = False
        self.powered = False
        self.asleep = self.sending = False
        self._tasks: list[asyncio.Task] = []
        air.listeners[node_id] = self

    # ---- power -----------------------------------------------------------------
    def power_on(self) -> None:
        self.powered, self.asleep, self.sending = True, False, False
        self.seq, self.last_seq, self.last_ack = 0, -1, (True, "")
        self.lease = [0.0, 0.0]
        self.boot = time.monotonic()
        self.awake_until = self.boot + self.AFTER_BOOT_S
        self.outbox: asyncio.Queue = asyncio.Queue()
        self.report_now = asyncio.Event()
        self._tasks = [asyncio.ensure_future(t) for t in (self._main(), self._sender(), self._pump_guard())]

    def power_off(self) -> None:
        self.powered = False
        for task in self._tasks:
            task.cancel()
        for ch in (0, 1):
            self._set_pump(ch, False)

    # ---- radio -----------------------------------------------------------------
    def can_hear(self) -> bool:
        return self.powered and not self.asleep and not self.sending

    def _queue(self, ftype: str, fields: dict) -> None:
        line = protocol.encode(Frame(ftype, self.id, self.seq, {k: str(v) for k, v in fields.items()}))
        self.seq = (self.seq + 1) & 0xFFFF
        self.outbox.put_nowait(line)

    async def _sender(self) -> None:
        while True:
            line = await self.outbox.get()
            self.sending = True
            await self.air.send(self.id, line)
            self.sending = False

    def hello(self) -> None:
        if self.drop_next_hello:
            self.drop_next_hello = False
            self.seq += 1
            return
        self._queue("HELLO", {"FW": "virtual", "CAP": "+".join(self.caps), "INT": self.interval_s, "DRY": self.dry_cm})

    def telemetry(self) -> None:
        f: dict[str, object] = {}
        if "SOIL" in self.caps:
            f["SR"] = round(1023 - self.soil_pct / 100 * 723)
        if "TANK" in self.caps:
            f["D"] = "NA" if self.distance_cm is None else self.distance_cm
        if "PUMP" in self.caps:
            f["P"] = int(self.pump[0])
        if "PUMP2" in self.caps:
            f["P2"] = int(self.pump[1])
        if "BAT" in self.caps:
            f["BV"] = f"{self.battery_v:.2f}"
        f["F"] = 2 if "TANK" in self.caps and self.distance_cm is None else 0
        f["UP"] = int(time.monotonic() - self.boot)
        self._queue("TEL", f)

    # ---- behaviour ---------------------------------------------------------------
    async def _main(self) -> None:
        extra, soil = self.extra_s, self.extra_s > 0
        await asyncio.sleep(0.5 + extra + (random.uniform(0, 0.2) if soil else 0))
        self.hello()
        while True:
            start = time.monotonic()
            self.telemetry()
            self.awake_until = max(self.awake_until, start + self.LISTEN_S)
            wait = self.interval_s + extra + (random.uniform(0, 0.2) if soil else 0)
            while (now := time.monotonic()) - start < wait:
                if self.report_now.is_set():
                    break
                if "SLP" in self.caps and self.interval_s >= self.SLEEP_FROM_S and now >= self.awake_until:
                    self.asleep = True
                    await asyncio.sleep(max(0.0, wait - (now - start)))
                    self.asleep = False
                    break
                before = self.interval_s
                await asyncio.sleep(0.05)
                if self.interval_s != before:
                    wait = self.interval_s
            self.report_now.clear()

    def hear(self, line: str) -> None:
        try:
            frame = protocol.decode(line)
        except ProtocolError:
            return
        if frame.node not in (self.id, protocol.BROADCAST) or frame.type not in ("CMD", "CFG", "PING"):
            return
        self.awake_until = max(self.awake_until, time.monotonic() + self.AFTER_COMMAND_S)
        if frame.type == "PING":
            self.hello()
            return
        if frame.seq != self.last_seq:
            self.last_ack = self._apply(frame)
            self.last_seq = frame.seq
        ok, err = self.last_ack
        self._queue("ACK", {"REF": frame.seq, "OK": int(ok), **({} if ok else {"ERR": err})})

    def _apply(self, frame: Frame) -> tuple[bool, str]:
        if frame.type == "CFG":
            if (value := frame.get_int("INT")) is not None:
                self.interval_s = value
            if (value := frame.get_int("DRY")) is not None:
                self.dry_cm = value
            return True, ""
        key = "PUMP" if "PUMP" in frame.fields else "PUMP2"
        ch = 0 if key == "PUMP" else 1
        if key not in self.caps:
            return False, "CAP"
        if frame.fields[key] == "0":
            self._set_pump(ch, False)
            return True, ""
        if self._dry():
            return False, "DRY"
        self.lease[ch] = time.monotonic() + (frame.get_int("DUR") or 0)
        self._set_pump(ch, True)
        return True, ""

    def _dry(self) -> bool:
        return self.dry_cm > 0 and self.distance_cm is not None and self.distance_cm > self.dry_cm

    def _set_pump(self, ch: int, on: bool) -> None:
        if self.pump[ch] != on:
            self.pump[ch] = on
            self.pump_log.append((time.monotonic(), ch + 1, on))
            if self.powered:
                self.report_now.set()

    async def _pump_guard(self) -> None:
        while True:
            await asyncio.sleep(0.2)
            for ch in (0, 1):
                if self.pump[ch] and (time.monotonic() >= self.lease[ch] or self._dry()):
                    self._set_pump(ch, False)


class VirtualReceiver:
    """The receiver Nano: passes lines between the air and one TCP client."""

    def __init__(self, air: Air) -> None:
        self.air = air
        self.sending = False
        self.writer: asyncio.StreamWriter | None = None
        self.server: asyncio.Server | None = None
        self.heard: list[tuple[float, str]] = []
        air.listeners[GATEWAY] = self

    def can_hear(self) -> bool:
        return self.writer is not None and not self.sending

    def hear(self, line: str) -> None:
        self.heard.append((time.monotonic(), line.strip()))
        if self.writer:
            self.writer.write(line.strip().encode() + b"\n# RSSI -72\r\n")

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        writer.write(b"# NeerMithran LoRa receiver ready (virtual)\r\n")
        try:
            while line := await reader.readline():
                self.sending = True
                await self.air.send(GATEWAY, line.decode())
                self.sending = False
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            self.sending = False
            if self.writer is writer:
                self.writer = None
            writer.close()

    async def plug_in(self, port: int) -> None:
        self.server = await asyncio.start_server(self._client, "127.0.0.1", port)

    async def unplug(self) -> None:
        if self.server:
            self.server.close()
            self.server = None
        if self.writer:
            self.writer.transport.abort()
            self.writer = None


def standard_field() -> tuple[Air, VirtualReceiver, dict[str, VirtualNode]]:
    air = Air()
    nodes = {
        "N01": VirtualNode(air, "N01", "SOIL+BAT+SLP", 20),
        "N02": VirtualNode(air, "N02", "SOIL+BAT+SLP", 20),
        "W01": VirtualNode(air, "W01", "TANK+PUMP+PUMP2", 15),
    }
    return air, VirtualReceiver(air), nodes


async def main(port: int = 9100) -> None:
    _, receiver, nodes = standard_field()
    await receiver.plug_in(port)
    for node in nodes.values():
        node.power_on()
    print(f"Virtual field running. Set the gateway's port to socket://127.0.0.1:{port}")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main(*(int(a) for a in sys.argv[1:2])))
