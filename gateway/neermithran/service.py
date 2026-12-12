"""The gateway: ties transports, storage, weather and decisions together."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any

from fastapi import WebSocket

from . import __version__, protocol
from .calibration import dry_cutoff_distance, soil_percent, tank_percent
from .config import DEFAULT_LINK, DEFAULT_LOCATION, Config
from .controller import COOLDOWN_S, LEASE_S, ZoneInputs, decide, needs_lease_renewal
from .db import Database
from .demo import Demo
from .link import CommandRejected, LinkManager, SerialTransport, Transport
from .protocol import Frame
from .auth import Auth
from .insights import Insights
from .simulator import SimulatorTransport
from .smoothing import MedianFilter
from .rangetest import RangeTest
from .telegram import TelegramBot
from .threshold import CROPS, base_for, compute_threshold
from .weather import WeatherService

log = logging.getLogger(__name__)

REAL_ZONE = ("Z1", "Zone 1")
SIM_ZONE = ("SIM", "Simulated field")
SIM_NAMES = {"SIM-L1": "Sim land node 1", "SIM-L2": "Sim land node 2", "SIM-W1": "Sim water node"}
MIN_OFFLINE_S = 20


class Hub:
    """Pushes live updates to every connected dashboard over WebSocket."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    def publish(self, kind: str, data: Any) -> None:
        if not self.clients:
            return
        message = json.dumps({"type": kind, "data": data}, default=str)
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, message))

    async def _send(self, ws: WebSocket, message: str) -> None:
        try:
            await ws.send_text(message)
        except Exception:  # client went away
            self.clients.discard(ws)


@dataclass
class ZoneRuntime:
    pump_on: bool = False          # last state reported by the pump node
    lease_until: float = 0.0
    run_started: float | None = None
    cooldown_until: float = 0.0
    manual_until: float = 0.0
    busy: bool = False
    last_reason: str = ""
    last_error: str | None = None
    decision: dict = field(default_factory=dict)


class Gateway:
    def __init__(self, config: Config, db: Database | None = None) -> None:
        self.config = config
        self.db = db or Database(config.db_path)
        self.hub = Hub()
        self.auth = Auth(self.db)
        self.link = LinkManager(self.on_frame, self.on_link_down)
        self.link.interval_for = self._report_interval
        self.link.on_rssi = self._on_rssi
        self.link.on_restart = self._on_node_restart
        self.insights = Insights(self.db, self.location, lambda level, msg: self.event(level, "weather", msg))
        self.weather = WeatherService(self.db, self.location, self.insights.predict_tomorrow)
        self.demo = Demo(self)
        self.zones: dict[str, ZoneRuntime] = {}
        self.online: dict[str, bool] = {}
        self.last_faults: dict[str, int] = {}
        self.smooth = MedianFilter()
        self.telegram = TelegramBot(self)
        self.rangetest = RangeTest(self)
        self.started_at = time.time()
        self._tasks: list[asyncio.Task] = []

    # ---- lifecycle ------------------------------------------------------------
    async def start(self) -> None:
        self._seed_defaults()
        self.apply_link_settings()
        self._tasks = [
            asyncio.create_task(self._weather_loop()),
            asyncio.create_task(self._control_loop()),
            asyncio.create_task(self._liveness_loop()),
        ]
        await self.telegram.start()

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await self.rangetest.stop()
        await self.telegram.stop()
        self.demo.shutdown()
        self.link.stop()
        self.db.close()

    def _seed_defaults(self) -> None:
        if self.db.get_setting("location") is None:
            self.db.set_setting("location", DEFAULT_LOCATION)
        if self.db.get_setting("link") is None:
            self.db.set_setting("link", DEFAULT_LINK)
        if self.db.get_zone(REAL_ZONE[0]) is None:
            self.db.create_zone(*REAL_ZONE)

    # ---- settings ---------------------------------------------------------------
    def location(self) -> dict:
        return self.db.get_setting("location", DEFAULT_LOCATION)

    def set_location(self, name: str, latitude: float, longitude: float) -> dict:
        loc = {"name": name, "latitude": latitude, "longitude": longitude}
        self.db.set_setting("location", loc)
        self.event("info", "settings", f"Farm location set to {name}")
        asyncio.ensure_future(self.refresh_weather())
        asyncio.ensure_future(self.insights.update(force=True))
        return loc

    def link_settings(self) -> dict:
        return self.db.get_setting("link", DEFAULT_LINK)

    def set_link_settings(self, serial_port: str, simulator: bool) -> dict:
        settings = {"serial_port": serial_port.strip(), "simulator": simulator}
        self.db.set_setting("link", settings)
        self.apply_link_settings()
        self.publish_status()
        return settings

    def apply_link_settings(self) -> None:
        settings = self.link_settings()
        wanted: dict[str, Transport] = {}
        port = settings.get("serial_port")
        if port:
            wanted[f"serial:{port}"] = SerialTransport(port)
        if settings.get("simulator"):
            resume = {}
            for node_id in SIM_NAMES:
                reading = self.db.latest_reading(node_id)
                if reading:
                    resume[node_id] = reading
            wanted["simulator"] = SimulatorTransport(resume)
            if self.db.get_zone(SIM_ZONE[0]) is None:
                self.db.create_zone(*SIM_ZONE)

        for name in list(self.link.transports):
            if name not in wanted:
                self.link.detach(name)
                log.info("transport %s stopped", name)
                if name == "simulator":
                    self._remove_simulated()
        for name, transport in wanted.items():
            if name not in self.link.transports:
                self.link.attach(transport)
                log.info("transport %s started", name)

    def _remove_simulated(self) -> None:
        for node in self.db.list_nodes():
            if node["simulated"]:
                self.delete_node(node["id"])
        if self.db.get_zone(SIM_ZONE[0]):
            self.delete_zone(SIM_ZONE[0])

    # ---- events / publishing ------------------------------------------------------
    def event(self, level: str, kind: str, message: str, node_id=None, zone_id=None) -> None:
        if self.demo.active:
            message = f"[DEMO] {message}"
        record = self.db.add_event(level, kind, message, node_id, zone_id)
        log.info("[%s] %s", level, message)
        self.hub.publish("event", record)
        self.telegram.alert(level, message)

    def publish_status(self) -> None:
        self.hub.publish("status", self.status())

    def status(self) -> dict:
        return {
            "version": __version__,
            "uptime_s": round(time.time() - self.started_at),
            "transports": self.link.status(),
            "link": self.link_settings(),
            "frames_in": self.link.frames_in,
            "frames_bad": self.link.frames_bad,
            "internet": self.weather.online and not self.demo.blackout,
            "location": self.location(),
        }

    # ---- nodes ----------------------------------------------------------------------
    def node_view(self, node: dict) -> dict:
        latest = self.db.latest_reading(node["id"])
        zone = self.db.get_zone(node["zone_id"]) if node["zone_id"] else None
        return {
            **node,
            "capabilities": [c for c in (node["capabilities"] or "").split("+") if c],
            "registered": bool(node["registered"]),
            "simulated": bool(node["simulated"]),
            "online": self.online.get(node["id"], False),
            "zone_name": zone["name"] if zone else None,
            "latest": latest,
        }

    def nodes(self) -> list[dict]:
        return [self.node_view(n) for n in self.db.list_nodes()]

    def network(self) -> dict:
        """Link quality per node, measured since the gateway started (or a reset)."""
        known = {n["id"]: n for n in self.db.list_nodes()}
        rows = []
        for stats in self.link.stats.view(time.time()):
            node = known.get(stats["node_id"])
            rows.append({
                **stats,
                "name": node["name"] if node else stats["node_id"],
                "simulated": bool(node["simulated"]) if node else stats["via"] == "simulator",
                "online": self.online.get(stats["node_id"], False),
                "report_interval_s": node["report_interval_s"] if node else None,
            })
        rows.sort(key=lambda r: (r["simulated"], r["node_id"]))
        avg = self.link.stats.avg_frame_bytes()
        return {
            "since": self.link.stats.since,
            "nodes": rows,
            "frames_in": self.link.frames_in,
            "frames_bad": self.link.frames_bad,
            "avg_frame_bytes": round(avg, 1) if avg else None,
        }

    def publish_node(self, node_id: str) -> None:
        node = self.db.get_node(node_id)
        if node:
            self.hub.publish("node", self.node_view(node))

    def _report_interval(self, node_id: str) -> float | None:
        node = self.db.get_node(node_id)
        return node.get("report_interval_s") if node else None

    def _startup_grace(self, members: list[dict]) -> float:
        return max((self._offline_after(n) for n in members), default=MIN_OFFLINE_S)

    def _offline_after(self, node: dict) -> float:
        interval = node.get("report_interval_s") or 5
        return max(MIN_OFFLINE_S, interval * 3)

    def update_node(self, node_id: str, changes: dict) -> dict | None:
        node = self.db.get_node(node_id)
        if node is None:
            return None
        interval = changes.pop("report_interval_s", None)
        if "registered" in changes:
            changes["registered"] = int(bool(changes["registered"]))
        if changes.get("registered") and not node["registered"]:
            if not changes.get("zone_id") and not node["zone_id"]:
                changes["zone_id"] = REAL_ZONE[0]
        if changes:
            self.db.update_node(node_id, **changes)
        node = self.db.get_node(node_id)
        if changes.get("registered") and node:
            self.event("info", "node", f"Node {node['name']} ({node_id}) registered", node_id, node["zone_id"])
        if interval:
            asyncio.ensure_future(self._send_config(node_id, {"INT": int(interval)}))
        asyncio.ensure_future(self.sync_node_config(node_id))
        self.publish_node(node_id)
        return self.node_view(node) if node else None

    def delete_node(self, node_id: str) -> None:
        self.db.delete_node(node_id)
        self.online.pop(node_id, None)
        self.hub.publish("node_deleted", {"id": node_id})

    def calibrate_soil(self, node_id: str, point: str) -> dict | None:
        raw = self.smooth.current(f"{node_id}:soil")
        if raw is None:
            latest = self.db.latest_reading(node_id)
            raw = latest.get("soil_raw") if latest else None
        if raw is None:
            raise ValueError("No soil reading yet from this node")
        raw = round(raw)
        field_name = "soil_dry_raw" if point == "dry" else "soil_wet_raw"
        self.db.update_node(node_id, **{field_name: raw})
        self.event("info", "node", f"Soil sensor on {node_id}: {point} point set to {raw}", node_id)
        self.publish_node(node_id)
        node = self.db.get_node(node_id)
        return self.node_view(node) if node else None

    async def ping(self, node_id: str) -> None:
        self.link.send(node_id, protocol.PING)

    async def _send_config(self, node_id: str, fields: dict) -> bool:
        try:
            await self.link.request(node_id, protocol.CFG, fields)
        except (TimeoutError, ConnectionError, CommandRejected) as exc:
            self.event("warning", "node", f"Could not update settings on {node_id}: {exc}", node_id)
            return False
        if "INT" in fields:
            self.db.update_node(node_id, report_interval_s=fields["INT"])
        if "DRY" in fields:
            self.db.update_node(node_id, node_dry_cm=fields["DRY"])
        self.publish_node(node_id)
        return True

    async def sync_node_config(self, node_id: str) -> None:
        """Push the tank-dry cut-off to a pump node if it differs."""
        node = self.db.get_node(node_id)
        if not node or not node["registered"] or node_id not in self.link.routes:
            return
        caps = (node["capabilities"] or "").split("+")
        if "PUMP" not in caps or "TANK" not in caps:
            return
        wanted = dry_cutoff_distance(node["tank_height_cm"], node["tank_offset_cm"], node["tank_min_pct"])
        if node["node_dry_cm"] != wanted:
            await self._send_config(node_id, {"DRY": wanted})

    # ---- inbound frames -----------------------------------------------------------
    def _on_rssi(self, node_id: str, dbm: int) -> None:
        self.db.add_rssi(node_id, dbm)
        self.rangetest.on_rssi(node_id, dbm)

    def on_frame(self, frame: Frame, transport: Transport) -> None:
        simulated = transport.name == "simulator"
        self.rangetest.on_frame(frame.node, frame.seq)
        node = self.db.get_node(frame.node)
        if self.demo.drops_frames_from(node):
            return  # demo "field unit failure": behave as if nothing arrived
        if node is None:
            node = self.db.create_node(frame.node, simulated=simulated)
            if simulated:
                self.db.update_node(
                    frame.node,
                    name=SIM_NAMES.get(frame.node, frame.node),
                    zone_id=SIM_ZONE[0],
                    registered=1,
                    tank_height_cm=100.0,
                )
            else:
                self.event(
                    "info",
                    "node",
                    f"New node {frame.node} detected — register it on the Nodes page",
                    frame.node,
                )

        now = time.time()
        self.db.update_node(frame.node, last_seen=now)
        if not self.online.get(frame.node):
            self.online[frame.node] = True
            if node["last_seen"] is not None and not simulated:
                self.event("info", "node", f"Node {node['name']} is back online", frame.node, node["zone_id"])

        if frame.type == protocol.HELLO:
            self._on_hello(frame)
        elif frame.type == protocol.TEL:
            self._on_telemetry(frame, now)
        self.publish_node(frame.node)

    def _on_node_restart(self, node_id: str) -> None:
        """The node's frame counter started over: it lost power or reset."""
        node = self.db.get_node(node_id)
        name = node["name"] if node else node_id
        self.event("warning", "node",
                   f"Node {name} restarted (power dip or reset) — check its power supply and wiring", node_id)

    def _on_hello(self, frame: Frame) -> None:
        self.db.update_node(
            frame.node,
            capabilities=frame.fields.get("CAP", ""),
            firmware=frame.fields.get("FW"),
            report_interval_s=frame.get_int("INT"),
            node_dry_cm=frame.get_int("DRY"),
        )
        asyncio.ensure_future(self.sync_node_config(frame.node))

    def _on_telemetry(self, frame: Frame, now: float) -> None:
        node = self.db.get_node(frame.node)
        assert node is not None
        soil_raw = frame.get_int("SR")
        distance = frame.get_float("D")
        # Raw values are stored as received; percentages come from a short
        # running median so sensor noise doesn't reach the charts or the pump.
        soil_smooth = self.smooth.add(f"{frame.node}:soil", soil_raw)
        distance_smooth = self.smooth.add(f"{frame.node}:distance", distance)
        pump = frame.get_int("P")
        faults = frame.get_int("F") or 0
        reading = {
            "node_id": frame.node,
            "ts": now,
            "soil_raw": soil_raw,
            "soil_pct": soil_percent(soil_smooth, node["soil_dry_raw"], node["soil_wet_raw"]),
            "temperature": frame.get_float("T"),
            "humidity": frame.get_float("H"),
            "distance_cm": distance,
            "tank_pct": tank_percent(distance_smooth, node["tank_height_cm"], node["tank_offset_cm"]),
            "pump": pump,
            "faults": faults,
        }
        if self.demo.active and not node["simulated"]:
            # Demo mode drives real hardware with a virtual environment.
            virtual_soil = self.demo.soil_for(node["zone_id"])
            if virtual_soil is not None and soil_raw is not None:
                reading["soil_pct"] = round(virtual_soil, 1)
            tank = self.demo.tank_override()
            if tank is not None and "TANK" in (node["capabilities"] or "").split("+"):
                reading["tank_pct"] = tank
        saved = self.db.add_reading(reading)
        self.hub.publish("reading", saved)

        previous = self.last_faults.get(frame.node, 0)
        new_faults = faults & ~previous
        if new_faults:
            for text in protocol.describe_faults(new_faults):
                self.event("warning", "fault", f"{node['name']}: {text}", frame.node, node["zone_id"])
        self.last_faults[frame.node] = faults

        if pump is not None and node["zone_id"] and node["registered"]:
            runtime = self.zone_runtime(node["zone_id"])
            if pump and not runtime.pump_on:
                runtime.run_started = now
            if not pump:
                runtime.run_started = None
                runtime.lease_until = 0.0
            runtime.pump_on = bool(pump)

    # ---- zones ------------------------------------------------------------------------
    def zone_runtime(self, zone_id: str) -> ZoneRuntime:
        runtime = self.zones.get(zone_id)
        if runtime is None:
            # Remember the last alert across restarts, so a restart does not
            # repeat a warning the user already got.
            saved = self.db.get_setting("zone_last_reason", {}) or {}
            runtime = self.zones[zone_id] = ZoneRuntime(last_reason=saved.get(zone_id, ""))
        return runtime

    def zone_members(self, zone_id: str) -> list[dict]:
        return [
            n for n in self.db.list_nodes()
            if n["zone_id"] == zone_id and n["registered"]
        ]

    def zone_view(self, zone: dict) -> dict:
        runtime = self.zone_runtime(zone["id"])
        return {
            **zone,
            "crop_label": CROPS.get(zone["crop"], CROPS["general"])["label"],
            "base": base_for(zone["crop"], zone["base_override"]),
            "pump_on": runtime.pump_on,
            "manual_until": runtime.manual_until,
            "cooldown_until": runtime.cooldown_until,
            "decision": runtime.decision,
            "nodes": [n["id"] for n in self.zone_members(zone["id"])],
        }

    def zone_list(self) -> list[dict]:
        return [self.zone_view(z) for z in self.db.list_zones()]

    def update_zone(self, zone_id: str, changes: dict) -> dict | None:
        if self.db.get_zone(zone_id) is None:
            return None
        if "crop" in changes and changes["crop"] not in CROPS:
            raise ValueError(f"unknown crop {changes['crop']}")
        if changes.get("mode") == "auto":
            self.zone_runtime(zone_id).manual_until = 0.0
        self.db.update_zone(zone_id, **changes)
        zone = self.db.get_zone(zone_id)
        asyncio.ensure_future(self.control_zone(zone_id))
        view = self.zone_view(zone)  # type: ignore[arg-type]
        self.hub.publish("zone", view)
        return view

    def create_zone(self, zone_id: str, name: str, crop: str) -> dict:
        zone = self.db.create_zone(zone_id, name, crop)
        view = self.zone_view(zone)
        self.hub.publish("zone", view)
        return view

    def delete_zone(self, zone_id: str) -> None:
        self.db.delete_zone(zone_id)
        self.zones.pop(zone_id, None)
        self.hub.publish("zone_deleted", {"id": zone_id})

    async def manual_pump(self, zone_id: str, on: bool, minutes: float, by: str | None = None) -> dict | None:
        zone = self.db.get_zone(zone_id)
        if zone is None:
            return None
        runtime = self.zone_runtime(zone_id)
        self.db.update_zone(zone_id, mode="manual")
        runtime.manual_until = time.time() + minutes * 60 if on else 0.0
        self.event(
            "info",
            "pump",
            f"{zone['name']}: manual pump {'ON for %g min' % minutes if on else 'OFF'}" + (f" — by {by}" if by else ""),
            zone_id=zone_id,
        )
        await self.control_zone(zone_id)
        return self.zone_view(self.db.get_zone(zone_id))  # type: ignore[arg-type]

    # ---- control loop -----------------------------------------------------------------
    def weather_snapshot(self) -> dict:
        """The weather every decision uses: the real one, or demo mode's."""
        real = self.weather.snapshot()
        return self.demo.weather(real) if self.demo.active else real

    async def control_all(self) -> None:
        weather = self.weather_snapshot()
        for zone in self.db.list_zones():
            await self.control_zone(zone["id"], weather)

    def threshold_for(self, zone: dict, weather: dict | None = None):
        weather = weather or self.weather_snapshot()
        base = base_for(zone["crop"], zone["base_override"])
        return compute_threshold(base, weather.get("tomorrow"), weather["source"], today=weather.get("today"))

    def _fresh(self, node: dict, reading: dict | None, now: float) -> bool:
        return (
            reading is not None
            and self.online.get(node["id"], False)
            and now - reading["ts"] <= self._offline_after(node)
        )

    async def control_zone(self, zone_id: str, weather: dict | None = None) -> None:
        zone = self.db.get_zone(zone_id)
        if zone is None:
            return
        runtime = self.zone_runtime(zone_id)
        if runtime.busy:
            return
        now = time.time()
        threshold = self.threshold_for(zone, weather)

        soil_values: list[float] = []
        pump_node: dict | None = None
        tank_pct = None
        members = self.zone_members(zone_id)
        for node in members:
            caps = (node["capabilities"] or "").split("+")
            reading = self.db.latest_reading(node["id"])
            fresh = self._fresh(node, reading, now)
            if "SOIL" in caps and fresh and reading["soil_pct"] is not None:
                soil_values.append(reading["soil_pct"])
            if "PUMP" in caps and self.online.get(node["id"]) and pump_node is None:
                pump_node = node
                if fresh and reading["tank_pct"] is not None:
                    tank_pct = reading["tank_pct"]

        z_pump_known = pump_node is not None
        soil = round(sum(soil_values) / len(soil_values), 1) if soil_values else None
        virtual_soil = self.demo.soil_for(zone_id)
        if virtual_soil is not None and soil is not None:
            soil = round(virtual_soil, 1)
        if self.demo.tank_override() is not None and pump_node is not None and not pump_node["simulated"]:
            tank_pct = self.demo.tank_override()
        inputs = ZoneInputs(
            mode=zone["mode"],
            now=now,
            soil_pct=soil,
            threshold=threshold.value,
            stop_at=threshold.stop_at,
            pump_available=pump_node is not None,
            pump_on=runtime.pump_on,
            tank_pct=tank_pct,
            tank_min_pct=pump_node["tank_min_pct"] if pump_node else 10.0,
            manual_until=runtime.manual_until,
            run_started=runtime.run_started,
            cooldown_until=runtime.cooldown_until,
            has_nodes=bool(members),
        )
        decision = decide(inputs)
        if decision.start_cooldown:
            runtime.cooldown_until = now + COOLDOWN_S
        if zone["mode"] == "manual" and runtime.manual_until and runtime.manual_until <= now:
            # A timed manual run is a one-off override: hand control back to auto.
            runtime.manual_until = 0.0
            self.db.update_zone(zone_id, mode="auto")
            zone = self.db.get_zone(zone_id)  # type: ignore[assignment]
            self.event("info", "pump", f"{zone['name']}: manual run finished — back to automatic control", zone_id=zone_id)
            decision = decide(replace(inputs, mode="auto", manual_until=0.0))

        runtime.decision = {
            **decision.to_dict(),
            "soil_pct": soil,
            "soil_sources": len(soil_values),
            "tank_pct": tank_pct,
            "pump_node": pump_node["id"] if pump_node else None,
            "threshold": threshold.to_dict(),
            "summary": threshold.summary,
            "updated_at": now,
            "error": runtime.last_error,
        }

        # Right after a restart nodes have not reported yet; give them the
        # offline timeout before warning that the pump node is missing.
        starting = not z_pump_known and now - self.started_at < self._startup_grace(members)
        if not starting and decision.reason != runtime.last_reason:
            if decision.level != "info":
                self.event(decision.level, "decision", f"{zone['name']}: {decision.reason}", zone_id=zone_id)
            saved = self.db.get_setting("zone_last_reason", {}) or {}
            saved[zone_id] = decision.reason
            self.db.set_setting("zone_last_reason", saved)
            runtime.last_reason = decision.reason

        if pump_node is not None and decision.want_on is not None:
            await self._actuate(zone, runtime, pump_node["id"], decision.want_on, decision.reason, now)
        self.hub.publish("zone", self.zone_view(zone))

    async def _actuate(self, zone: dict, runtime: ZoneRuntime, node_id: str, want_on: bool, reason: str, now: float) -> None:
        if want_on and not needs_lease_renewal(runtime.pump_on, runtime.lease_until, now):
            return
        if not want_on and not runtime.pump_on:
            return
        runtime.busy = True
        fields = {"PUMP": 1, "DUR": LEASE_S} if want_on else {"PUMP": 0}
        was_on = runtime.pump_on
        try:
            await self.link.request(node_id, protocol.CMD, fields)
        except CommandRejected as exc:
            runtime.last_error = f"Pump node refused: {exc.reason}"
            self.event("critical" if exc.reason == "DRY" else "warning", "pump", f"{zone['name']}: {runtime.last_error}", node_id, zone["id"])
            return
        except (TimeoutError, ConnectionError) as exc:
            runtime.last_error = str(exc)
            self.event("critical", "pump", f"{zone['name']}: pump command failed — {exc}", node_id, zone["id"])
            return
        finally:
            runtime.busy = False
        runtime.last_error = None
        if want_on:
            runtime.lease_until = time.time() + LEASE_S
            if not was_on:
                runtime.run_started = time.time()
                runtime.pump_on = True
                self.event("info", "pump", f"{zone['name']}: pump ON — {reason}", node_id, zone["id"])
        else:
            runtime.pump_on = False
            runtime.lease_until = 0.0
            runtime.run_started = None
            self.event("info", "pump", f"{zone['name']}: pump OFF — {reason}", node_id, zone["id"])

    async def _control_loop(self) -> None:
        while True:
            await asyncio.sleep(self.config.control_interval_s)
            try:
                await self.control_all()
            except Exception:  # keep the loop alive no matter what
                log.exception("control loop error")

    # ---- weather -------------------------------------------------------------------------
    async def refresh_weather(self) -> dict:
        was_online = self.weather.online
        before = self.weather.snapshot()["source"]
        await self.weather.refresh()
        snap = self.weather.snapshot()
        if snap["source"] != before or was_online != self.weather.online:
            labels = {
                "live": "live forecast",
                "cached": "cached forecast (offline)",
                "predicted": "local prediction (offline model)",
                "static": "fixed crop threshold (no forecast)",
            }
            level = "info" if snap["source"] == "live" else "warning"
            self.event(level, "weather", f"Weather source: {labels[snap['source']]}")
        snap = self.weather_snapshot()
        self.hub.publish("weather", snap)
        self.publish_status()
        return snap

    async def _weather_loop(self) -> None:
        while True:
            try:
                await self.refresh_weather()
                if self.weather.online:
                    await self.insights.update()
            except Exception:
                log.exception("weather loop error")
            # Retry sooner while offline so we notice when the internet returns.
            delay = self.config.weather_refresh_s if self.weather.online else 120
            await asyncio.sleep(delay)

    # ---- liveness ------------------------------------------------------------------------
    def fail_real_nodes(self, reason: str) -> None:
        """Demo: every real node goes offline now (its frames are being ignored)."""
        for node in self.db.list_nodes():
            if node["simulated"] or not self.online.get(node["id"]):
                continue
            self.online[node["id"]] = False
            if node["zone_id"]:
                runtime = self.zone_runtime(node["zone_id"])
                if "PUMP" in (node["capabilities"] or "").split("+"):
                    # Nothing renews the pump's lease now, so the node stops it within 60 s.
                    runtime.pump_on = False
                    runtime.lease_until = 0.0
                    runtime.run_started = None
            level = "warning" if node["registered"] else "info"
            self.event(level, "node", f"Node {node['name']} went offline ({reason})", node["id"], node["zone_id"])
            self.publish_node(node["id"])
        self.publish_status()

    def on_link_down(self, link_name: str, node_ids: list[str]) -> None:
        """The USB/LoRa link was unplugged: its nodes are offline right away."""
        for node_id in node_ids:
            if not self.online.get(node_id):
                continue
            self.online[node_id] = False
            node = self.db.get_node(node_id)
            if node:
                level = "warning" if node["registered"] else "info"
                self.event(level, "node", f"Node {node['name']} went offline (link {link_name.split(':')[-1]} disconnected)", node_id, node["zone_id"])
            self.publish_node(node_id)
        self.publish_status()

    async def _liveness_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            now = time.time()
            for node in self.db.list_nodes():
                if not self.online.get(node["id"]) or node["last_seen"] is None:
                    continue
                if now - node["last_seen"] > self._offline_after(node):
                    self.online[node["id"]] = False
                    level = "warning" if node["registered"] else "info"
                    self.event(level, "node", f"Node {node['name']} went offline", node["id"], node["zone_id"])
                    self.publish_node(node["id"])
            self.publish_status()
