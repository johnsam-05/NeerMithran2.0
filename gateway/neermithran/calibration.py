"""Convert raw node readings into percentages using per-node calibration."""

from __future__ import annotations


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def soil_percent(raw: float | None, dry_raw: int, wet_raw: int) -> float | None:
    """Map a raw ADC soil reading to 0-100 %.

    Works whichever way the sensor runs (most read *lower* when wetter).
    """
    if raw is None or dry_raw == wet_raw:
        return None
    pct = (raw - dry_raw) / (wet_raw - dry_raw) * 100
    return round(_clamp(pct, 0, 100), 1)


def tank_percent(
    distance_cm: float | None, height_cm: float | None, offset_cm: float = 0
) -> float | None:
    """Water level in % from the ultrasonic distance.

    ``height_cm``: sensor face to tank bottom (empty).
    ``offset_cm``: sensor face to the "full" water line.
    """
    if distance_cm is None or not height_cm or height_cm <= offset_cm:
        return None
    pct = (height_cm - distance_cm) / (height_cm - offset_cm) * 100
    return round(_clamp(pct, 0, 100), 1)


def dry_cutoff_distance(height_cm: float | None, offset_cm: float, min_pct: float) -> int:
    """Distance (cm) at which the tank counts as dry; 0 disables the cut-off."""
    if not height_cm or height_cm <= offset_cm or min_pct <= 0:
        return 0
    distance = height_cm - (min_pct / 100) * (height_cm - offset_cm)
    return max(1, int(distance))
