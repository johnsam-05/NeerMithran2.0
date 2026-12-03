"""Weather-aware dynamic irrigation threshold.

Instead of a fixed "pump on below 30 %", each zone's threshold moves with
tomorrow's forecast:

    threshold = crop base
              + drying adjustment  (tomorrow's evapotranspiration, ET0)
              - rain adjustment    (rain expected today or tomorrow,
                                      x probability, whichever is larger)
              clamped to safe limits

Every adjustment carries a plain-language reason so the dashboard can explain
the decision to a farmer (and to reviewers).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Starting points per crop (soil moisture % at which to start irrigating).
# These are deliberately simple defaults; the dashboard lets the farmer
# override the base for each zone.
CROPS: dict[str, dict] = {
    "general": {"label": "General", "base": 35},
    "tomato": {"label": "Tomato", "base": 40},
    "chilli": {"label": "Chilli", "base": 40},
    "brinjal": {"label": "Brinjal", "base": 40},
    "banana": {"label": "Banana", "base": 45},
    "paddy": {"label": "Paddy", "base": 60},
    "groundnut": {"label": "Groundnut", "base": 30},
    "cotton": {"label": "Cotton", "base": 30},
    "maize": {"label": "Maize", "base": 35},
}

MIN_THRESHOLD = 15.0
MAX_THRESHOLD = 75.0
HYSTERESIS = 8.0          # pump stops this many % above the start threshold
ET0_REFERENCE = 4.0       # mm/day considered "normal" drying
ET0_GAIN = 3.0            # % threshold change per mm/day of ET0 difference
ET0_LIMITS = (-6.0, 10.0)
RAIN_GAIN = 1.5           # % threshold drop per mm of expected rain
RAIN_LIMIT = 20.0


@dataclass
class Adjustment:
    label: str
    delta: float
    detail: str


@dataclass
class ThresholdResult:
    base: float
    value: float
    stop_at: float
    source: str  # live | cached | static
    adjustments: list[Adjustment] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def summary(self) -> str:
        if not self.adjustments:
            return f"{self.value:.0f}% (base value, no forecast adjustment)"
        reasons = "; ".join(a.detail for a in self.adjustments)
        return f"{self.base:.0f}% → {self.value:.0f}% because {reasons}"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def base_for(crop: str, override: float | None = None) -> float:
    if override is not None:
        return float(override)
    return float(CROPS.get(crop, CROPS["general"])["base"])


def _effective_rain(day: dict | None) -> tuple[float, float, float]:
    """(expected mm, forecast mm, probability %) for one forecast day."""
    if not day:
        return 0.0, 0.0, 0.0
    rain_mm = day.get("rain_mm") or 0.0
    rain_prob = day.get("rain_prob")
    if rain_prob is None:
        rain_prob = 100.0 if rain_mm > 0 else 0.0
    return rain_mm * rain_prob / 100, rain_mm, rain_prob


def compute_threshold(base: float, tomorrow: dict | None, source: str, today: dict | None = None) -> ThresholdResult:
    """Compute the start/stop thresholds for one zone.

    ``tomorrow`` (and optionally ``today``) are daily forecasts with optional
    keys ``et0``, ``temp_max``, ``rain_mm``, ``rain_prob``. Evaporation is
    taken from tomorrow; rain from whichever day expects more, so the pump
    also holds off on the morning of a rainy afternoon.
    """
    adjustments: list[Adjustment] = []

    if tomorrow:
        et0 = tomorrow.get("et0")
        temp_max = tomorrow.get("temp_max")
        if et0 is not None:
            delta = round(_clamp((et0 - ET0_REFERENCE) * ET0_GAIN, *ET0_LIMITS), 1)
            if delta:
                feel = "hot/dry" if delta > 0 else "mild"
                extra = f", {temp_max:.0f} °C" if temp_max is not None else ""
                adjustments.append(
                    Adjustment(
                        "Evaporation",
                        delta,
                        f"tomorrow is {feel} (ET₀ {et0:.1f} mm{extra})",
                    )
                )

        effective, rain_mm, rain_prob = _effective_rain(tomorrow)
        when = "tomorrow"
        today_effective, today_mm, today_prob = _effective_rain(today)
        if today_effective > effective:
            effective, rain_mm, rain_prob, when = today_effective, today_mm, today_prob, "today"
        delta = -round(_clamp(effective * RAIN_GAIN, 0, RAIN_LIMIT), 1)
        if delta:
            adjustments.append(
                Adjustment(
                    "Rain",
                    delta,
                    f"{rain_mm:.1f} mm rain expected {when} ({rain_prob:.0f}% chance)",
                )
            )

    value = round(_clamp(base + sum(a.delta for a in adjustments), MIN_THRESHOLD, MAX_THRESHOLD), 1)
    stop_at = round(min(value + HYSTERESIS, 95.0), 1)
    return ThresholdResult(base, value, stop_at, source if tomorrow else "static", adjustments)
