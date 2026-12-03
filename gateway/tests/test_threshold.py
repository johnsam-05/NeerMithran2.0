import pytest

from neermithran.threshold import (
    HYSTERESIS,
    MAX_THRESHOLD,
    MIN_THRESHOLD,
    base_for,
    compute_threshold,
)


def test_no_forecast_uses_base():
    result = compute_threshold(35, None, "live")
    assert result.value == 35
    assert result.stop_at == 35 + HYSTERESIS
    assert result.source == "static"
    assert result.adjustments == []


def test_hot_dry_day_raises_threshold():
    result = compute_threshold(35, {"et0": 6.0, "temp_max": 37, "rain_mm": 0, "rain_prob": 5}, "live")
    assert result.value == pytest.approx(41)
    assert result.adjustments[0].label == "Evaporation"
    assert "37 °C" in result.summary


def test_rainy_day_lowers_threshold():
    result = compute_threshold(35, {"et0": 4.0, "rain_mm": 10, "rain_prob": 80}, "cached")
    # 10 mm * 80 % = 8 mm effective -> -12 %
    assert result.value == pytest.approx(23)
    assert result.source == "cached"
    assert [a.label for a in result.adjustments] == ["Rain"]


def test_threshold_is_clamped():
    wet = compute_threshold(20, {"et0": 1.0, "rain_mm": 60, "rain_prob": 100}, "live")
    dry = compute_threshold(70, {"et0": 9.0, "rain_mm": 0}, "live")
    assert wet.value == MIN_THRESHOLD
    assert dry.value == MAX_THRESHOLD


def test_rain_without_probability_counts_fully():
    result = compute_threshold(35, {"rain_mm": 2}, "live")
    assert result.value == pytest.approx(32)


def test_base_for_crop_and_override():
    assert base_for("paddy") == 60
    assert base_for("unknown-crop") == 35
    assert base_for("paddy", 50) == 50


def test_rain_today_counts_when_larger_than_tomorrow():
    tomorrow = {"et0": 4.0, "rain_mm": 2, "rain_prob": 50}
    today = {"et0": 4.0, "rain_mm": 12, "rain_prob": 90}
    result = compute_threshold(35, tomorrow, "live", today=today)
    rain = [a for a in result.adjustments if a.label == "Rain"][0]
    assert "today" in rain.detail
    assert result.value < compute_threshold(35, tomorrow, "live").value
