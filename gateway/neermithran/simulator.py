"""In-process simulated field: a few virtual nodes that speak real NMP frames.

Used for development, testing and to show how the system scales beyond the
single real demo node. Simulated nodes are always flagged as such on the
dashboard. Time runs faster than real life so changes are visible quickly.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from dataclasses import dataclass, field
from typing import Callable

from . import protocol
from .protocol import Frame, ProtocolError, SeqCounter

TICK_S = 5.0
DRY_RAW, WET_RAW = 1023, 300


@dataclass
class SimNode:
    node_id: str
    caps: list[str]
    seq: SeqCounter = field(default_factory=SeqCounter)
    soil_pct: float = 45.0
    last_gateway_seq: int = -1
    last_ack: tuple[bool, str] = (True, "")
    dry_cm: int = 0
    interval_s: int = 5
    battery_v: float | None = None


class SimulatedField:
    """Three fields: 1 and 2 are watered by the two pumps of one water node;
    field 3 only measures. The land nodes run on a battery and a solar panel."""

    def __init__(self, tank_height_cm: float = 100.0) -> None:
        self.land = [
            SimNode("SIM-L1", ["SOIL", "DHT", "BAT"], soil_pct=38.0, battery_v=3.95),
            SimNode("SIM-L2", ["SOIL", "BAT"], soil_pct=44.0, battery_v=3.85),
            SimNode("SIM-L3", ["SOIL", "BAT"], soil_pct=52.0, battery_v=3.75),
        ]
        self.water = SimNode("SIM-W1", ["TANK", "PUMP", "PUMP2"])
        self.tank_height_cm = tank_height_cm
        self.tank_pct = 80.0
        self.pump_on = {1: False, 2: False}
        self.lease_end = {1: 0.0, 2: 0.0}
        self.started = time.time()

    @property
    def nodes(self) -> list[SimNode]:
        return [*self.land, self.water]

    def step(self) -> None:
        now = time.time()
        for ch in self.pump_on:
            if self.pump_on[ch] and (now >= self.lease_end[ch] or self._tank_dry()):
                self.pump_on[ch] = False
        hour = (now / 3600) % 24
        heat = 0.5 + 0.5 * math.sin((hour - 9) / 24 * 2 * math.pi)  # warmer in the afternoon
        for number, node in enumerate(self.land, start=1):
            if self.pump_on.get(number):
                node.soil_pct += random.uniform(1.6, 2.4)
            else:
                node.soil_pct -= 0.15 + 0.25 * heat + random.uniform(-0.05, 0.05)
            node.soil_pct = max(5.0, min(95.0, node.soil_pct))
            # charging in the middle of the day, slowly draining otherwise
            node.battery_v += 0.002 if 8 <= hour < 16 else -0.0003
            node.battery_v = max(3.3, min(4.15, node.battery_v))
        running = sum(self.pump_on.values())
        if running:
            self.tank_pct -= 0.6 * running
        else:
            self.tank_pct += 0.08  # slow refill from a borewell
        self.tank_pct = max(0.0, min(100.0, self.tank_pct))

    def _distance_cm(self) -> float:
        return round(self.tank_height_cm * (1 - self.tank_pct / 100) + random.uniform(-0.3, 0.3), 1)

    def _tank_dry(self) -> bool:
        return self.water.dry_cm > 0 and self._distance_cm() > self.water.dry_cm

    def _temperature(self) -> tuple[float, float]:
        hour = (time.time() / 3600) % 24
        temp = 27 + 5 * math.sin((hour - 9) / 24 * 2 * math.pi) + random.uniform(-0.3, 0.3)
        hum = 70 - 15 * math.sin((hour - 9) / 24 * 2 * math.pi) + random.uniform(-1, 1)
        return round(temp, 1), round(hum, 1)

    # ---- frames -------------------------------------------------------------
    def frame(self, node: SimNode, ftype: str, fields: dict) -> str:
        return protocol.encode(Frame(ftype, node.node_id, node.seq.next(), fields))

    def hello(self, node: SimNode) -> str:
        return self.frame(
            node,
            "HELLO",
            {"FW": "sim-1.0", "CAP": "+".join(node.caps), "INT": node.interval_s, "DRY": node.dry_cm},
        )

    def telemetry(self, node: SimNode) -> str:
        fields: dict[str, object] = {}
        if "SOIL" in node.caps:
            raw = DRY_RAW - node.soil_pct / 100 * (DRY_RAW - WET_RAW)
            fields["SR"] = int(raw + random.uniform(-4, 4))
        if "DHT" in node.caps:
            fields["T"], fields["H"] = self._temperature()
        if "TANK" in node.caps:
            fields["D"] = self._distance_cm()
        if "PUMP" in node.caps:
            fields["P"] = int(self.pump_on[1])
        if "PUMP2" in node.caps:
            fields["P2"] = int(self.pump_on[2])
        if node.battery_v is not None:
            fields["BV"] = f"{node.battery_v + random.uniform(-0.01, 0.01):.2f}"
        fields["F"] = 0
        fields["UP"] = int(time.time() - self.started)
        return self.frame(node, "TEL", fields)

    def handle(self, line: str) -> list[Callable[[], str]]:
        """React to a gateway frame; returns the replies still to be sent.

        Each reply is built when it is sent, so its sequence number is taken
        at that moment and frames always leave in sequence order (like a
        real node), even when a periodic report goes out in between.
        """
        try:
            frame = protocol.decode(line)
        except ProtocolError:
            return []
        targets = [n for n in self.nodes if frame.node in (n.node_id, protocol.BROADCAST)]
        replies: list[Callable[[], str]] = []
        for node in targets:
            if frame.type == protocol.PING:
                replies.append(lambda node=node: self.hello(node))
                continue
            if frame.type not in (protocol.CMD, protocol.CFG):
                continue
            if frame.seq == node.last_gateway_seq:
                ok, err = node.last_ack
            else:
                ok, err = self._apply(node, frame)
                node.last_gateway_seq = frame.seq
                node.last_ack = (ok, err)
            fields = {"REF": frame.seq, "OK": int(ok)}
            if not ok:
                fields["ERR"] = err
            replies.append(lambda node=node, fields=fields: self.frame(node, "ACK", fields))
            if ok and frame.type == protocol.CMD:
                replies.append(lambda node=node: self.telemetry(node))
        return replies

    def _apply(self, node: SimNode, frame: Frame) -> tuple[bool, str]:
        if frame.type == protocol.CFG:
            if "INT" in frame.fields:
                node.interval_s = frame.get_int("INT") or node.interval_s
            if "DRY" in frame.fields:
                node.dry_cm = frame.get_int("DRY") or 0
            return True, ""
        if "PUMP" not in node.caps:
            return False, "CAP"
        key = next((k for k in ("PUMP", "PUMP2") if k in frame.fields), None)
        if key is None:
            return False, "ARG"
        if key not in node.caps:
            return False, "CAP"
        ch = 2 if key == "PUMP2" else 1
        if frame.fields[key] == "0":
            self.pump_on[ch] = False
            return True, ""
        duration = frame.get_int("DUR")
        if not duration or not 1 <= duration <= 900:
            return False, "ARG"
        if self._tank_dry():
            return False, "DRY"
        self.pump_on[ch] = True
        self.lease_end[ch] = time.time() + duration
        return True, ""


class SimulatorTransport:
    name = "simulator"

    def __init__(self, resume: dict[str, dict] | None = None) -> None:
        """``resume`` maps node id -> last stored reading, so a restart
        continues from where the simulated field was instead of jumping."""
        self.field = SimulatedField()
        for node in self.field.land:
            soil = (resume or {}).get(node.node_id, {}).get("soil_pct")
            if soil is not None:
                node.soil_pct = float(soil)
        tank = (resume or {}).get(self.field.water.node_id, {}).get("tank_pct")
        if tank is not None:
            self.field.tank_pct = float(tank)
        self._task: asyncio.Task | None = None
        self._on_line = None
        self.running = False

    def start(self, loop: asyncio.AbstractEventLoop, on_line) -> None:
        self._on_line = on_line
        self.running = True
        self._task = loop.create_task(self._run())

    async def _run(self) -> None:
        for node in self.field.nodes:
            self._emit(self.field.hello(node))
        while True:
            await asyncio.sleep(TICK_S)
            self.field.step()
            for node in self.field.nodes:
                self._emit(self.field.telemetry(node))

    def _emit(self, line: str) -> None:
        if self._on_line:
            self._on_line(self, line.strip())

    def stop(self) -> None:
        self.running = False
        if self._task:
            self._task.cancel()

    def send(self, line: str) -> None:
        loop = asyncio.get_running_loop()
        for i, reply in enumerate(self.field.handle(line)):
            # Small delay, like a real radio round-trip; replies keep their order.
            loop.call_later(0.05 + 0.01 * i, lambda build=reply: self._emit(build()))

    def status(self) -> dict:
        return {
            "name": self.name,
            "kind": "simulator",
            "connected": self.running,
            "nodes": [n.node_id for n in self.field.nodes],
        }
