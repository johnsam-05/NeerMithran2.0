"""Demo mode: a controlled environment for showing the system to reviewers.

While demo mode is on, the *real* hardware is driven by a made-up
environment instead of the real one:

- **Weather**: a scenario (normal day, hot summer, heavy rain tomorrow,
  raining now) or hand-set values replace the downloaded forecast, so every
  zone's start/stop levels — and the real pump — follow it.
- **Internet blackout**: the gateway behaves as if it were offline, at a
  chosen stage of the fallback chain: saved forecast → offline ML prediction
  (the real trained model) → fixed crop level.
- **Virtual soil**: real soil can't change on cue, so zones with real nodes
  get a simulated soil moisture that dries with the scenario's heat, rises
  in rain, and rises while the real pump runs. Readings from real soil
  sensors are replaced by it (and marked in the event log as DEMO).
- **Tank level**: can be overridden (e.g. 0 % to show the dry-tank block).
- **Field unit failure**: frames from real nodes are ignored, so they go
  offline and the pump stops by itself when its 60 s lease runs out.
- **Speed**: makes the virtual soil change 5 or 20 times faster.

What demo mode can NOT override: the node's own dry-tank cut-off (measured
by its ultrasonic sensor) and its maximum run time. Demo state lives only
in memory; restarting the gateway ends it.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .service import Gateway

log = logging.getLogger(__name__)

TICK_S = 1.0
SPEEDS = (1, 5, 20)
BLACKOUT_STAGES = ("off", "cached", "predicted", "static")
START_SOIL = 45.0

# Virtual soil rates, in % per second at speed 1 ("demo pace", already much
# faster than a real field so a story fits in a few minutes).
DRY_RATE_PER_ET0 = 0.01        # 4 mm/day of evaporation -> 0.04 %/s (~2.4 %/min)
RAIN_RATE_PER_MM_H = 0.03      # 8 mm/h of rain -> +0.24 %/s
PUMP_RATE = 0.5                # real pump running -> +0.5 %/s

SCENARIOS: dict[str, dict[str, Any]] = {
    "normal": {
        "label": "Normal day",
        "summary": "Warm, dry day. Soil dries slowly; the pump starts at the crop's usual level.",
        "temp_max": 32.0, "temp_min": 24.0, "humidity": 65.0,
        "rain_today": 0.0, "rain_tomorrow": 0.0, "rain_prob": 10.0, "rain_now": 0.0,
        "condition": "Partly cloudy",
    },
    "summer": {
        "label": "Hot summer",
        "summary": "41 °C and dry air. Evaporation is high, so the pump starts earlier and soil dries fast.",
        "temp_max": 41.0, "temp_min": 29.0, "humidity": 30.0,
        "rain_today": 0.0, "rain_tomorrow": 0.0, "rain_prob": 0.0, "rain_now": 0.0,
        "condition": "Clear sky, very hot",
    },
    "rain_tomorrow": {
        "label": "Heavy rain tomorrow",
        "summary": "25 mm of rain is coming. The pump holds off even though the soil is getting dry.",
        "temp_max": 29.0, "temp_min": 23.0, "humidity": 85.0,
        "rain_today": 0.0, "rain_tomorrow": 25.0, "rain_prob": 90.0, "rain_now": 0.0,
        "condition": "Heavy rain",
    },
    "raining": {
        "label": "Raining now",
        "summary": "It is raining: the soil gets wetter by itself and the pump stays off.",
        "temp_max": 27.0, "temp_min": 22.0, "humidity": 95.0,
        "rain_today": 30.0, "rain_tomorrow": 10.0, "rain_prob": 80.0, "rain_now": 8.0,
        "condition": "Rain",
    },
}

WEATHER_KEYS = ("temp_max", "temp_min", "humidity", "rain_today", "rain_tomorrow", "rain_prob", "rain_now", "condition")


def estimate_et0(temp_max: float, humidity: float, rain_mm: float) -> float:
    """A rough daily evaporation (mm) from the demo's temperature and humidity."""
    et0 = 4.0 + (temp_max - 32) * 0.35 - (humidity - 60) * 0.03 - (2.0 if rain_mm > 5 else 0.0)
    return round(max(1.0, min(9.0, et0)), 1)


@dataclass
class DemoState:
    active: bool = False
    scenario: str = "normal"
    temp_max: float = 32.0
    temp_min: float = 24.0
    humidity: float = 65.0
    rain_today: float = 0.0
    rain_tomorrow: float = 0.0
    rain_prob: float = 10.0
    rain_now: float = 0.0
    condition: str = "Partly cloudy"
    blackout: str = "off"
    tank_pct: float | None = None       # None = real tank reading
    node_down: bool = False
    speed: int = 1
    soil: dict[str, float] = field(default_factory=dict)  # zone id -> virtual soil %
    started_at: float | None = None


class Demo:
    def __init__(self, gateway: "Gateway") -> None:
        self.gw = gateway
        self.state = DemoState()
        self._task: asyncio.Task | None = None
        self._last_tick: float | None = None

    # ---- what is overridden ----------------------------------------------------
    @property
    def active(self) -> bool:
        return self.state.active

    @property
    def blackout(self) -> bool:
        return self.active and self.state.blackout != "off"

    def demo_zones(self) -> list[str]:
        """Zones with at least one real (non-simulated) registered node."""
        zones = []
        for zone in self.gw.db.list_zones():
            members = self.gw.zone_members(zone["id"])
            if any(not n["simulated"] for n in members):
                zones.append(zone["id"])
        return zones

    def drops_frames_from(self, node: dict | None) -> bool:
        return self.active and self.state.node_down and node is not None and not node["simulated"]

    def soil_for(self, zone_id: str | None) -> float | None:
        if not self.active or zone_id is None:
            return None
        return self.state.soil.get(zone_id)

    def tank_override(self) -> float | None:
        return self.state.tank_pct if self.active else None

    def et0(self, tomorrow: bool = True) -> float:
        s = self.state
        return estimate_et0(s.temp_max, s.humidity, s.rain_tomorrow if tomorrow else s.rain_today)

    # ---- weather -----------------------------------------------------------------
    def weather(self, real: dict) -> dict:
        """The weather snapshot the whole gateway uses while demo mode is on."""
        s = self.state
        now = time.time()
        today_d = date.today()

        def day(offset: int, rain: float, prob: float, et0: float) -> dict:
            return {
                "date": (today_d + timedelta(days=offset)).isoformat(),
                "condition": s.condition,
                "temp_max": s.temp_max,
                "temp_min": s.temp_min,
                "rain_mm": rain,
                "rain_prob": prob,
                "et0": et0,
                "wind_max": 8.0,
                "humidity_mean": s.humidity,
            }

        today = day(0, s.rain_today, 100.0 if s.rain_today > 0 else s.rain_prob, self.et0(False))
        tomorrow = day(1, s.rain_tomorrow, s.rain_prob, self.et0(True))
        snap = {
            **real,
            "demo": True,
            "source": "live",
            "online": True,
            "last_error": None,
            "fetched_at": now,
            "age_s": 0,
            "current": {
                "temperature": round(s.temp_max - (1 if s.rain_now else 2), 1),
                "humidity": s.humidity,
                "wind": 8.0,
                "condition": s.condition,
            },
            "today": today,
            "tomorrow": tomorrow,
            "prediction": None,
            "days": [today, tomorrow, day(2, s.rain_tomorrow / 2, s.rain_prob / 2, self.et0(True))],
        }
        offline = {"online": False, "last_error": "No internet (demo blackout)", "current": None}
        if s.blackout == "cached":
            saved = now - 6 * 3600
            return {**snap, **offline, "source": "cached", "fetched_at": saved, "age_s": 6 * 3600}
        if s.blackout in ("predicted", "static"):
            base = {**snap, **offline, "fetched_at": None, "age_s": None, "today": None, "tomorrow": None, "days": []}
            prediction = self.gw.insights.predict_tomorrow() if s.blackout == "predicted" else None
            if prediction is None:
                return {**base, "source": "static"}
            return {**base, "source": "predicted", "tomorrow": prediction, "prediction": prediction}
        return snap

    # ---- control -----------------------------------------------------------------
    def view(self) -> dict:
        s = self.state
        zone_names = {z["id"]: z["name"] for z in self.gw.db.list_zones()}
        return {
            **asdict(s),
            "label": SCENARIOS.get(s.scenario, {}).get("label", "Custom"),
            "et0": self.et0(),
            "zones": [
                {"id": z, "name": zone_names.get(z, z), "soil": round(s.soil.get(z, START_SOIL), 1)}
                for z in (self.demo_zones() if s.active else [])
            ],
            "scenarios": [{"id": k, "label": v["label"], "summary": v["summary"]} for k, v in SCENARIOS.items()],
            "speeds": list(SPEEDS),
        }

    def update(self, changes: dict) -> dict:
        s = self.state
        was_active = s.active
        if changes.get("active") is False:
            if was_active:
                self._stop()
            return self.view()
        if changes.get("active") and not was_active:
            self._start()

        if "scenario" in changes and changes["scenario"]:
            name = changes["scenario"]
            if name not in SCENARIOS:
                raise ValueError(f"unknown scenario {name}")
            s.scenario = name
            for key in WEATHER_KEYS:
                setattr(s, key, SCENARIOS[name][key])
            if s.active:
                self.gw.event("info", "demo", f"Scenario: {SCENARIOS[name]['label']}")
        weather_changed = [k for k in WEATHER_KEYS if k in changes and k != "condition" and changes[k] is not None]
        for key in weather_changed:
            setattr(s, key, float(changes[key]))
        if weather_changed and "scenario" not in changes:
            s.scenario = "custom"
            s.condition = self._condition()
        if changes.get("blackout") is not None:
            if changes["blackout"] not in BLACKOUT_STAGES:
                raise ValueError("unknown blackout stage")
            if s.active and changes["blackout"] != s.blackout:
                labels = {
                    "off": "internet back",
                    "cached": "internet lost — using the saved forecast",
                    "predicted": "saved forecast too old — using the offline ML prediction",
                    "static": "no forecast at all — using the fixed crop level",
                }
                self.gw.event("warning" if changes["blackout"] != "off" else "info", "weather",
                              f"Internet blackout: {labels[changes['blackout']]}")
            s.blackout = changes["blackout"]
        if changes.get("tank_real"):
            s.tank_pct = None
        elif changes.get("tank_pct") is not None:
            s.tank_pct = max(0.0, min(100.0, float(changes["tank_pct"])))
        if changes.get("speed") is not None:
            if changes["speed"] not in SPEEDS:
                raise ValueError("speed must be 1, 5 or 20")
            s.speed = changes["speed"]
        for zone_id, pct in (changes.get("soil") or {}).items():
            s.soil[zone_id] = max(5.0, min(95.0, float(pct)))
        if changes.get("node_down") is not None and changes["node_down"] != s.node_down:
            s.node_down = bool(changes["node_down"])
            if s.active and s.node_down:
                self.gw.fail_real_nodes("field unit failure (demo)")
        self._after_change()
        return self.view()

    def _condition(self) -> str:
        s = self.state
        if s.rain_now > 0:
            return "Rain"
        if s.rain_tomorrow >= 10 and s.rain_prob >= 50:
            return "Rain expected"
        if s.temp_max >= 38:
            return "Clear sky, very hot"
        return "Partly cloudy"

    def _start(self) -> None:
        s = self.state
        s.active = True
        s.started_at = time.time()
        s.soil = {z: START_SOIL for z in self.demo_zones()}
        self._last_tick = time.monotonic()
        self.gw.event("info", "demo", "Demo mode started: weather, soil and faults are now simulated on the real hardware")
        self._task = asyncio.ensure_future(self._loop())

    def shutdown(self) -> None:
        """Gateway is stopping: end the demo without touching anything else."""
        if self._task:
            self._task.cancel()
            self._task = None
        self.state = DemoState()

    def _stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        self.gw.event("info", "demo", "Demo mode ended: real weather and sensors are back")
        self.state = DemoState()
        self._after_change()

    def _after_change(self) -> None:
        self.gw.hub.publish("demo", self.view())
        self.gw.hub.publish("weather", self.gw.weather_snapshot())
        self.gw.publish_status()
        asyncio.ensure_future(self.gw.control_all())

    # ---- virtual soil -------------------------------------------------------------
    def tick(self, dt: float) -> None:
        s = self.state
        step = dt * s.speed
        for zone_id in self.demo_zones():
            soil = s.soil.setdefault(zone_id, START_SOIL)
            runtime = self.gw.zone_runtime(zone_id)
            if runtime.pump_on:
                soil += PUMP_RATE * step
            if s.rain_now > 0:
                soil += RAIN_RATE_PER_MM_H * s.rain_now * step
            else:
                soil -= DRY_RATE_PER_ET0 * self.et0(False) * step
            s.soil[zone_id] = round(max(5.0, min(95.0, soil)), 2)

    async def _loop(self) -> None:
        last_publish = 0.0
        while True:
            await asyncio.sleep(TICK_S)
            try:
                now = time.monotonic()
                self.tick(now - (self._last_tick or now))
                self._last_tick = now
                for zone_id in self.demo_zones():
                    await self.gw.control_zone(zone_id)
                if now - last_publish >= 2:
                    last_publish = now
                    self.gw.hub.publish("demo", self.view())
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("demo loop error")
