from datetime import date, timedelta

from neermithran.backtest import FieldModel, compare, simulate


def weather(days: int, rain_every: int = 0, rain_mm: float = 20.0, et0: float = 5.0) -> list[dict]:
    start = date(2025, 1, 1)
    out = []
    for i in range(days):
        rain = rain_mm if rain_every and i % rain_every == rain_every - 1 else 0.0
        out.append({"date": (start + timedelta(days=i)).isoformat(), "et0": et0, "temp_max": 32.0, "rain_mm": rain})
    return out


def test_dry_season_needs_the_same_water_with_any_threshold():
    days = weather(120)
    fixed = simulate(days, 35, "fixed")
    dynamic = simulate(days, 35, "dynamic")
    # No rain: every strategy has to replace the same evaporation.
    assert abs(fixed["water_mm"] - dynamic["water_mm"]) <= 2 * FieldModel().pump_mm_per_hour
    assert fixed["stress_hours"] == 0


def test_dynamic_threshold_skips_watering_before_rain():
    # Soil crosses the 35 % threshold today; 30 mm of rain falls tomorrow.
    days = weather(3, et0=4.0)
    days[1]["rain_mm"] = 30.0
    model = FieldModel(start_pct=38.0)
    fixed = simulate(days, 35, "fixed", model)
    dynamic = simulate(days, 35, "dynamic", model)
    assert fixed["water_mm"] > 0
    assert dynamic["water_mm"] == 0
    # Holding off lets the soil dip a little before the afternoon rain.
    assert dynamic["stress_hours"] <= 3


def test_sensors_use_less_water_than_a_timer():
    report = compare(weather(180, rain_every=6, rain_mm=12.0, et0=4.0), 35)
    s = report["strategies"]
    assert s["dynamic"]["water_mm"] <= s["fixed"]["water_mm"] < s["timer"]["water_mm"]
    assert report["saved_vs_timer"]["water_pct"] > 30


def test_report_shape():
    report = compare(weather(70, rain_every=10), 40, FieldModel(area_m2=1000))
    assert report["period"]["days"] == 69
    assert len(report["daily"]) == 69
    assert {"month", "timer_mm", "fixed_mm", "dynamic_mm", "rain_mm"} <= set(report["monthly"][0])
    saved = report["saved_vs_timer"]
    assert saved["water_litres"] == round(saved["water_mm"] * 1000)
