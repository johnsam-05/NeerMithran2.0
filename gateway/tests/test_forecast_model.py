import json
import math
import random
from datetime import date, timedelta

import pytest

from neermithran.forecast_model import ForecastModel, fit_ridge, train


def synthetic_history(years: int = 3, seed: int = 1) -> list[dict]:
    """Weather where tomorrow really depends on today, so a model can beat averages."""
    rng = random.Random(seed)
    start = date(2022, 1, 1)
    days = []
    humidity = 70.0
    for i in range(365 * years):
        d = start + timedelta(days=i)
        season = math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25)
        humidity = max(40.0, min(98.0, 0.6 * humidity + 0.4 * (70 + 15 * season) + rng.gauss(0, 8)))
        tmax = 33 - 0.12 * (humidity - 70) + rng.gauss(0, 1)
        days.append({"date": d.isoformat(), "temp_max": tmax, "temp_min": tmax - 8, "temp_mean": tmax - 4,
                     "humidity_mean": humidity})
    for today, tomorrow in zip(days, days[1:]):
        tomorrow["et0"] = max(0.5, 0.25 * today["temp_max"] - 0.03 * (today["humidity_mean"] - 70) - 3 + rng.gauss(0, 0.3))
        tomorrow["rain_mm"] = rng.uniform(2, 20) if today["humidity_mean"] + rng.gauss(0, 6) > 80 else 0.0
    days[0]["et0"], days[0]["rain_mm"] = 4.0, 0.0
    return days


def test_ridge_recovers_a_line():
    xs = [[x] for x in range(10)]
    w = fit_ridge(xs, [2 + 3 * x for x in range(10)], alpha=0.0)
    assert w == pytest.approx([2, 3], abs=1e-6)


def test_model_beats_seasonal_averages_on_unseen_year():
    model = train(synthetic_history(), 8.7, 77.7)
    m = model.metrics
    assert m["test_days"] == 365
    assert m["et0_mae"] < m["et0_mae_seasonal"]
    assert m["rain_accuracy"] > m["rain_accuracy_seasonal"]


def test_model_survives_json_and_predicts():
    model = ForecastModel.from_dict(json.loads(json.dumps(train(synthetic_history(), 8.7, 77.7).to_dict())))
    humid = model.predict(date(2026, 6, 1), {"temp_max": 30, "temp_min": 22, "humidity": 95})
    dry = model.predict(date(2026, 6, 1), {"temp_max": 35, "temp_min": 27, "humidity": 50})
    assert humid["rain_prob"] > dry["rain_prob"]
    assert dry["et0"] > humid["et0"]
    assert humid["method"] == "local sensors"
    seasonal = model.predict(date(2026, 6, 1), None)
    assert seasonal["method"] == "seasonal average"
    assert 0 <= seasonal["rain_prob"] <= 100


def test_training_needs_two_years():
    with pytest.raises(ValueError):
        train(synthetic_history(years=1), 8.7, 77.7)
