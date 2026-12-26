from dataclasses import replace

from neermithran.controller import MAX_RUN_S, ZoneInputs, decide, needs_lease_renewal

BASE = ZoneInputs(
    mode="auto",
    now=10_000.0,
    soil_pct=50.0,
    threshold=40.0,
    stop_at=48.0,
    pump_available=True,
    pump_on=False,
)


def test_dry_soil_starts_pump():
    d = decide(replace(BASE, soil_pct=30))
    assert d.want_on is True
    assert "below threshold" in d.reason


def test_hysteresis_keeps_pump_running_inside_band():
    assert decide(replace(BASE, soil_pct=44, pump_on=True, run_started=9_900)).want_on is True
    assert decide(replace(BASE, soil_pct=44, pump_on=False)).want_on is False


def test_reaching_stop_level_stops_pump():
    d = decide(replace(BASE, soil_pct=48, pump_on=True, run_started=9_900))
    assert d.want_on is False


def test_tank_low_blocks_everything():
    d = decide(replace(BASE, soil_pct=10, tank_pct=8))
    assert d.want_on is False
    assert d.level == "critical"
    d = decide(replace(BASE, mode="manual", manual_until=20_000, tank_pct=5))
    assert d.want_on is False


def test_manual_mode():
    assert decide(replace(BASE, mode="manual", manual_until=10_300)).want_on is True
    assert decide(replace(BASE, mode="manual", manual_until=0, soil_pct=5)).want_on is False


def test_long_run_triggers_cooldown():
    d = decide(replace(BASE, soil_pct=30, pump_on=True, run_started=10_000 - MAX_RUN_S))
    assert d.want_on is False
    assert d.start_cooldown
    d = decide(replace(BASE, soil_pct=30, cooldown_until=10_500))
    assert d.want_on is False
    assert "Resting" in d.reason


def test_missing_data():
    assert decide(replace(BASE, has_nodes=False)).level == "info"
    assert decide(replace(BASE, pump_available=False)).want_on is None
    assert decide(replace(BASE, soil_pct=None)).want_on is False


def test_lease_renewal():
    assert needs_lease_renewal(False, 0, 100)
    assert needs_lease_renewal(True, 120, 100)
    assert not needs_lease_renewal(True, 150, 100)


def test_unknown_tank_level_blocks_automatic_watering_only():
    d = decide(replace(BASE, soil_pct=10, tank_unknown=True))
    assert d.want_on is False and d.level == "warning"
    assert decide(replace(BASE, mode="manual", manual_until=20_000, tank_unknown=True)).want_on is True
