"""Irrigation decision for one zone.

``decide`` is a pure function so the rules are easy to test and explain.
The gateway service calls it every few seconds and turns the answer into
pump commands.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

MAX_RUN_S = 20 * 60      # gateway-side limit before forcing a rest
COOLDOWN_S = 10 * 60
LEASE_S = 60             # each pump command keeps the pump on for 60 s
RENEW_BEFORE_S = 30      # renew the lease when less than this remains


@dataclass
class ZoneInputs:
    mode: str                     # auto | manual
    now: float
    soil_pct: float | None
    threshold: float
    stop_at: float
    pump_available: bool
    pump_on: bool
    tank_pct: float | None = None
    tank_min_pct: float = 10.0
    manual_until: float = 0.0
    run_started: float | None = None
    cooldown_until: float = 0.0
    has_nodes: bool = True
    monitor_only: bool = False
    tank_unknown: bool = False    # a tank is set up, but its sensor gives no level


@dataclass
class Decision:
    want_on: bool | None          # None = nothing we can do
    reason: str
    level: str = "info"           # info | warning | critical
    start_cooldown: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def decide(z: ZoneInputs) -> Decision:
    if not z.has_nodes:
        return Decision(None, "No registered nodes in this zone yet")

    if z.monitor_only:
        if z.soil_pct is None:
            return Decision(None, "Measuring only — waiting for a soil reading")
        return Decision(None, "Measuring only — this zone has no watering")

    if not z.pump_available:
        return Decision(None, "No pump node online in this zone", "warning")

    if z.tank_pct is not None and z.tank_pct <= z.tank_min_pct:
        return Decision(
            False,
            f"Tank at {z.tank_pct:.0f}% (minimum {z.tank_min_pct:.0f}%) — pump blocked to avoid running dry",
            "critical",
        )

    if z.mode == "manual":
        if z.manual_until > z.now:
            mins = max(1, round((z.manual_until - z.now) / 60))
            return Decision(True, f"Manual: pump on for about {mins} more min")
        return Decision(False, "Manual mode: pump off")

    if z.tank_unknown:
        # Nobody is watching in automatic mode, and the pump must not run dry.
        return Decision(False, "No tank level — not irrigating; check the tank sensor", "warning")

    if z.cooldown_until > z.now:
        mins = max(1, round((z.cooldown_until - z.now) / 60))
        return Decision(False, f"Resting after a long run ({mins} min left)", "warning")

    if z.soil_pct is None:
        return Decision(False, "No fresh soil reading — not irrigating", "warning")

    if z.pump_on and z.run_started is not None and z.now - z.run_started >= MAX_RUN_S:
        return Decision(
            False,
            f"Pump ran {MAX_RUN_S // 60} min without reaching {z.stop_at:.0f}% — check sensor and pipe",
            "warning",
            start_cooldown=True,
        )

    if z.soil_pct < z.threshold:
        return Decision(True, f"Soil {z.soil_pct:.0f}% is below threshold {z.threshold:.0f}%")

    if z.soil_pct >= z.stop_at:
        return Decision(False, f"Soil {z.soil_pct:.0f}% reached stop level {z.stop_at:.0f}%")

    if z.pump_on:
        return Decision(True, f"Watering until soil reaches {z.stop_at:.0f}% (now {z.soil_pct:.0f}%)")
    return Decision(False, f"Soil {z.soil_pct:.0f}% is fine (threshold {z.threshold:.0f}%)")


def needs_lease_renewal(pump_on: bool, lease_until: float, now: float) -> bool:
    return not pump_on or lease_until - now < RENEW_BEFORE_S
