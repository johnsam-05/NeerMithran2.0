"""Water-savings report: replay past seasons with different irrigation strategies.

Three strategies run on the same observed weather for the farm's location:

- timer:   a fixed amount every morning, matched to the month's average crop
           need (how most farms are watered without sensors);
- fixed:   a soil-moisture sensor with a fixed threshold (a typical sensor
           project);
- dynamic: NeerMithran's weather-aware threshold.

They run
hour by hour, with a simple soil "bucket" model:

- the crop draws water out of the root zone (ET0 x crop coefficient), slowing
  down when the soil gets dry (water stress);
- rain refills it; anything above field capacity drains away and is lost;
- the pump adds water whenever the controller says so (start below the
  threshold, stop at threshold + hysteresis), exactly like the gateway.

The fixed strategy always uses the crop's base threshold. The dynamic one
recomputes it every day from the next day's weather, using the same
``compute_threshold`` the gateway uses. The "forecast" is the weather that
actually happened, with rain given an 80 % chance (forecasts are never
certain); real forecasts are less accurate, so treat the result as an upper
bound on what the dynamic threshold can do.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .threshold import compute_threshold

ACRE_M2 = 4046.86


@dataclass
class FieldModel:
    mm_per_pct: float = 0.5          # 0-100 % sensor range ~ 50 mm of plant-available water
                                     # (vegetables, ~30 cm roots, loamy soil)
    crop_coefficient: float = 1.0
    pump_mm_per_hour: float = 4.0    # how fast the pump wets the zone
    stress_below_pct: float = 25.0   # below this the crop is under water stress
    start_pct: float = 60.0
    area_m2: float = ACRE_M2


# Share of the day's evaporation in each hour (daylight sine curve, 06-18 h).
_RAW = [max(0.0, math.sin(math.pi * (h + 0.5 - 6) / 12)) if 6 <= h < 18 else 0.0 for h in range(24)]
ET_SHARE = [w / sum(_RAW) for w in _RAW]
# Rain usually falls in the afternoon and evening.
RAIN_HOURS = range(14, 22)


def forecast_for(day: dict) -> dict:
    """What a forecast issued the day before would (optimistically) have said."""
    rain = day.get("rain_mm") or 0.0
    return {
        "et0": day.get("et0"),
        "temp_max": day.get("temp_max"),
        "rain_mm": rain,
        "rain_prob": 80.0 if rain >= 1.0 else 10.0,
    }


STRATEGIES = ("timer", "fixed", "dynamic")
TIMER_HOUR = 6


def monthly_need(days: list[dict], crop_coefficient: float) -> dict[int, float]:
    """Average daily crop water need per calendar month (what a timer is set to)."""
    sums: dict[int, list[float]] = {}
    for d in days:
        sums.setdefault(int(d["date"][5:7]), []).append((d.get("et0") or 0.0) * crop_coefficient)
    return {month: sum(v) / len(v) for month, v in sums.items()}


def simulate(days: list[dict], base: float, strategy: str, model: FieldModel | None = None,
             need: dict[int, float] | None = None) -> dict:
    """Run one strategy over consecutive days of observed weather."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}")
    m = model or FieldModel()
    need = need or monthly_need(days, m.crop_coefficient)
    dynamic = strategy == "dynamic"
    soil = m.start_pct
    pump = False
    water_mm = drained_mm = 0.0
    pump_hours = stress_hours = events = 0
    monthly: dict[str, dict] = {}
    daily: list[dict] = []

    for i in range(len(days) - 1):
        day, tomorrow = days[i], days[i + 1]
        if dynamic:
            threshold = compute_threshold(base, forecast_for(tomorrow), "live", today=forecast_for(day))
        else:
            threshold = compute_threshold(base, None, "live")
        start, stop = threshold.value, threshold.stop_at
        et_day = (day.get("et0") or 0.0) * m.crop_coefficient
        rain_per_hour = (day.get("rain_mm") or 0.0) / len(RAIN_HOURS)
        month = monthly.setdefault(day["date"][:7], {"water_mm": 0.0, "rain_mm": 0.0, "stress_hours": 0})
        month["rain_mm"] += day.get("rain_mm") or 0.0
        day_water = 0.0
        low = soil
        timer_left = need.get(int(day["date"][5:7]), 0.0) if strategy == "timer" else 0.0
        if timer_left:
            events += 1

        for hour in range(24):
            stress = min(1.0, soil / m.stress_below_pct) if m.stress_below_pct else 1.0
            soil -= et_day * ET_SHARE[hour] * stress / m.mm_per_pct
            if hour in RAIN_HOURS:
                soil += rain_per_hour / m.mm_per_pct

            if strategy == "timer":
                add = min(timer_left, m.pump_mm_per_hour) if hour >= TIMER_HOUR else 0.0
                timer_left -= add
            else:
                if not pump and soil < start:
                    pump = True
                    events += 1
                elif pump and soil >= stop:
                    pump = False
                add = m.pump_mm_per_hour if pump else 0.0
            if add:
                soil += add / m.mm_per_pct
                day_water += add
                pump_hours += add / m.pump_mm_per_hour

            if soil > 100.0:
                drained_mm += (soil - 100.0) * m.mm_per_pct
                soil = 100.0
            soil = max(0.0, soil)
            low = min(low, soil)
            if soil < m.stress_below_pct:
                stress_hours += 1
                month["stress_hours"] += 1

        water_mm += day_water
        month["water_mm"] += day_water
        daily.append({"date": day["date"], "soil_pct": round(soil, 1), "low_pct": round(low, 1),
                      "threshold": start, "water_mm": round(day_water, 1)})

    return {
        "water_mm": round(water_mm, 1),
        "water_litres": round(water_mm * m.area_m2),
        "pump_hours": round(pump_hours, 1),
        "irrigations": events,
        "stress_hours": stress_hours,
        "drained_mm": round(drained_mm, 1),
        "monthly": {k: {**v, "water_mm": round(v["water_mm"], 1), "rain_mm": round(v["rain_mm"], 1)}
                    for k, v in monthly.items()},
        "daily": daily,
    }


def _saving(reference: dict, other: dict, area_m2: float) -> dict:
    saved = reference["water_mm"] - other["water_mm"]
    return {
        "water_mm": round(saved, 1),
        "water_litres": round(saved * area_m2),
        "water_pct": round(100 * saved / reference["water_mm"], 1) if reference["water_mm"] else 0.0,
        "pump_hours": round(reference["pump_hours"] - other["pump_hours"], 1),
        "stress_hours": reference["stress_hours"] - other["stress_hours"],
    }


def compare(days: list[dict], base: float, model: FieldModel | None = None,
            need_from: list[dict] | None = None) -> dict:
    """Run all strategies over the same weather.

    ``need_from`` is the history a farmer would have set their timer from
    (defaults to ``days`` itself).
    """
    m = model or FieldModel()
    need = monthly_need(need_from or days, m.crop_coefficient)
    runs = {name: simulate(days, base, name, m, need) for name in STRATEGIES}
    months = sorted(runs["fixed"]["monthly"])
    rain_by_date = {d["date"]: d.get("rain_mm") for d in days}
    return {
        "period": {"start": days[0]["date"], "end": days[-2]["date"], "days": len(days) - 1} if len(days) > 1 else None,
        "base": base,
        "model": asdict(m),
        "strategies": {name: {k: v for k, v in run.items() if k not in ("monthly", "daily")} for name, run in runs.items()},
        "saved_vs_fixed": _saving(runs["fixed"], runs["dynamic"], m.area_m2),
        "saved_vs_timer": _saving(runs["timer"], runs["dynamic"], m.area_m2),
        "monthly": [
            {
                "month": month,
                "rain_mm": runs["fixed"]["monthly"][month]["rain_mm"],
                **{f"{name}_mm": runs[name]["monthly"].get(month, {}).get("water_mm", 0.0) for name in STRATEGIES},
            }
            for month in months
        ],
        "daily": [
            {"date": f["date"], "timer_pct": t["soil_pct"], "fixed_pct": f["soil_pct"], "dynamic_pct": d["soil_pct"],
             "dynamic_threshold": d["threshold"], "rain_mm": rain_by_date.get(f["date"])}
            for t, f, d in zip(runs["timer"]["daily"], runs["fixed"]["daily"], runs["dynamic"]["daily"])
        ],
    }
