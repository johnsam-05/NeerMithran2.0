"""Local forecast model: predicts tomorrow's weather without the internet.

Used only when there is no usable forecast (no internet for longer than the
saved forecast covers). It is trained on the farm location's observed weather
history and predicts, for tomorrow:

- ET0 (evaporation)      — ridge regression
- chance of rain (>=1 mm) — logistic regression
- rain amount if it rains — monthly average of rainy days

from what the gateway can still measure offline: the date and today's
temperature and humidity from the field nodes' DHT11 sensors. Without any
local readings it falls back to the seasonal averages for the date.

Pure Python on purpose: it trains in a second on a few years of daily data
and runs unchanged on a Raspberry Pi without numpy or scikit-learn.
"""

from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

RAIN_DAY_MM = 1.0
FEATURES = ["doy_sin", "doy_cos", "temp_max", "temp_min", "temp_mean", "humidity", "temp_range", "d_temp_max", "d_humidity"]
TEST_DAYS = 365


# ---- small linear-algebra helpers ------------------------------------------------
def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve a x = b (Gaussian elimination with partial pivoting)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        if abs(m[col][col]) < 1e-12:
            continue
        for r in range(n):
            if r != col:
                factor = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    return [m[i][n] / m[i][i] if abs(m[i][i]) > 1e-12 else 0.0 for i in range(n)]


def _dot(w: list[float], x: list[float]) -> float:
    return sum(a * b for a, b in zip(w, x))


def _sigmoid(z: float) -> float:
    if z < -30:
        return 0.0
    if z > 30:
        return 1.0
    return 1.0 / (1.0 + math.exp(-z))


def fit_ridge(xs: list[list[float]], ys: list[float], alpha: float = 1.0) -> list[float]:
    """Weights for [1, *x] minimising squared error + alpha * |w|^2 (no penalty on the bias)."""
    rows = [[1.0, *x] for x in xs]
    k = len(rows[0])
    a = [[sum(r[i] * r[j] for r in rows) + (alpha if i == j and i > 0 else 0.0) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(k)]
    return _solve(a, b)


def fit_logistic(xs: list[list[float]], ys: list[int], alpha: float = 0.01, steps: int = 400, lr: float = 0.5) -> list[float]:
    rows = [[1.0, *x] for x in xs]
    k = len(rows[0])
    w = [0.0] * k
    n = len(rows)
    for _ in range(steps):
        grad = [0.0] * k
        for r, y in zip(rows, ys):
            err = _sigmoid(_dot(w, r)) - y
            for i in range(k):
                grad[i] += err * r[i]
        for i in range(k):
            w[i] -= lr * (grad[i] / n + (alpha * w[i] if i > 0 else 0.0))
    return w


# ---- features ------------------------------------------------------------------
def features(target: date, today: dict, yesterday: dict | None) -> dict[str, float] | None:
    """Model inputs for predicting ``target`` from today's (and yesterday's) observations."""
    needed = ("temp_max", "temp_min", "humidity")
    if any(today.get(k) is None for k in needed):
        return None
    doy = target.timetuple().tm_yday
    tmax, tmin, rh = today["temp_max"], today["temp_min"], today["humidity"]
    tmean = today.get("temp_mean") if today.get("temp_mean") is not None else (tmax + tmin) / 2
    prev = yesterday if yesterday and all(yesterday.get(k) is not None for k in needed) else today
    return {
        "doy_sin": math.sin(2 * math.pi * doy / 365.25),
        "doy_cos": math.cos(2 * math.pi * doy / 365.25),
        "temp_max": tmax,
        "temp_min": tmin,
        "temp_mean": tmean,
        "humidity": rh,
        "temp_range": tmax - tmin,
        "d_temp_max": tmax - prev["temp_max"],
        "d_humidity": rh - prev["humidity"],
    }


def _observation(day: dict) -> dict:
    return {
        "temp_max": day.get("temp_max"),
        "temp_min": day.get("temp_min"),
        "temp_mean": day.get("temp_mean"),
        "humidity": day.get("humidity_mean"),
    }


def build_dataset(days: list[dict]) -> list[tuple[dict[str, float], dict]]:
    """(features from day i, observed weather of day i+1) pairs."""
    pairs = []
    for i in range(1, len(days) - 1):
        target = date.fromisoformat(days[i + 1]["date"])
        if target - date.fromisoformat(days[i]["date"]) != timedelta(days=1):
            continue
        f = features(target, _observation(days[i]), _observation(days[i - 1]))
        if f is not None and days[i + 1].get("et0") is not None and days[i + 1].get("rain_mm") is not None:
            pairs.append((f, days[i + 1]))
    return pairs


# ---- model -----------------------------------------------------------------------
@dataclass
class Climatology:
    """Seasonal averages per calendar month."""

    et0: dict[int, float] = field(default_factory=dict)
    rain_freq: dict[int, float] = field(default_factory=dict)
    rain_amount: dict[int, float] = field(default_factory=dict)  # mean mm on rainy days

    @classmethod
    def from_days(cls, days: list[dict]) -> "Climatology":
        by_month: dict[int, list[dict]] = {}
        for d in days:
            by_month.setdefault(int(d["date"][5:7]), []).append(d)
        clim = cls()
        for month, items in by_month.items():
            rains = [d["rain_mm"] for d in items if (d.get("rain_mm") or 0) >= RAIN_DAY_MM]
            clim.et0[month] = sum(d["et0"] for d in items) / len(items)
            clim.rain_freq[month] = len(rains) / len(items)
            clim.rain_amount[month] = sum(rains) / len(rains) if rains else 0.0
        return clim

    def month(self, month: int, table: dict) -> float:
        # JSON round-trips turn the int keys into strings.
        return table.get(month, table.get(str(month), 0.0))  # type: ignore[call-overload]


@dataclass
class ForecastModel:
    means: list[float]
    stds: list[float]
    et0_weights: list[float]
    rain_weights: list[float]
    climatology: Climatology
    metrics: dict
    trained_at: float
    samples: int
    history_start: str
    history_end: str
    latitude: float
    longitude: float

    def _scaled(self, f: dict[str, float]) -> list[float]:
        return [(f[name] - m) / s for name, m, s in zip(FEATURES, self.means, self.stds)]

    def predict(self, target: date, today: dict | None, yesterday: dict | None = None) -> dict:
        """Tomorrow's weather in the same shape as a forecast day."""
        month = target.month
        clim = self.climatology
        amount = clim.month(month, clim.rain_amount)
        f = features(target, today, yesterday) if today else None
        if f is None:
            et0 = clim.month(month, clim.et0)
            prob = clim.month(month, clim.rain_freq)
            method = "seasonal average"
        else:
            x = self._scaled(f)
            et0 = max(0.0, _dot(self.et0_weights, [1.0, *x]))
            prob = _sigmoid(_dot(self.rain_weights, [1.0, *x]))
            method = "local sensors"
        return {
            "date": target.isoformat(),
            "condition": "Local prediction",
            "weather_code": None,
            "temp_max": today.get("temp_max") if today else None,
            "temp_min": today.get("temp_min") if today else None,
            "rain_mm": round(amount, 1),
            "rain_prob": round(100 * prob),
            "et0": round(et0, 2),
            "wind_max": None,
            "humidity_mean": today.get("humidity") if today else None,
            "method": method,
        }

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ForecastModel":
        data = dict(data)
        clim = data.pop("climatology")
        return cls(climatology=Climatology(**clim), **data)


def _standardise(rows: list[dict[str, float]]) -> tuple[list[float], list[float]]:
    means = [sum(r[n] for r in rows) / len(rows) for n in FEATURES]
    stds = []
    for n, m in zip(FEATURES, means):
        var = sum((r[n] - m) ** 2 for r in rows) / len(rows)
        stds.append(math.sqrt(var) or 1.0)
    return means, stds


def _fit(pairs, latitude, longitude, days) -> ForecastModel:
    rows = [f for f, _ in pairs]
    means, stds = _standardise(rows)
    xs = [[(f[n] - m) / s for n, m, s in zip(FEATURES, means, stds)] for f in rows]
    et0_w = fit_ridge(xs, [t["et0"] for _, t in pairs])
    rain_w = fit_logistic(xs, [1 if t["rain_mm"] >= RAIN_DAY_MM else 0 for _, t in pairs])
    return ForecastModel(
        means=means, stds=stds, et0_weights=et0_w, rain_weights=rain_w,
        climatology=Climatology.from_days(days), metrics={}, trained_at=time.time(),
        samples=len(pairs), history_start=days[0]["date"], history_end=days[-1]["date"],
        latitude=latitude, longitude=longitude,
    )


def evaluate(model: ForecastModel, pairs) -> dict:
    """Errors of the model vs plain seasonal averages on unseen days."""
    clim = model.climatology
    et0_err = clim_err = 0.0
    hits = clim_hits = 0
    brier = clim_brier = 0.0
    for f, actual in pairs:
        target = date.fromisoformat(actual["date"])
        x = model._scaled(f)
        et0 = _dot(model.et0_weights, [1.0, *x])
        prob = _sigmoid(_dot(model.rain_weights, [1.0, *x]))
        c_et0 = clim.month(target.month, clim.et0)
        c_prob = clim.month(target.month, clim.rain_freq)
        rained = 1 if actual["rain_mm"] >= RAIN_DAY_MM else 0
        et0_err += abs(et0 - actual["et0"])
        clim_err += abs(c_et0 - actual["et0"])
        hits += int((prob >= 0.5) == bool(rained))
        clim_hits += int((c_prob >= 0.5) == bool(rained))
        brier += (prob - rained) ** 2
        clim_brier += (c_prob - rained) ** 2
    n = len(pairs) or 1
    return {
        "test_days": len(pairs),
        "et0_mae": round(et0_err / n, 2),
        "et0_mae_seasonal": round(clim_err / n, 2),
        "rain_accuracy": round(100 * hits / n, 1),
        "rain_accuracy_seasonal": round(100 * clim_hits / n, 1),
        "rain_brier": round(brier / n, 3),
        "rain_brier_seasonal": round(clim_brier / n, 3),
    }


def train(days: list[dict], latitude: float, longitude: float) -> ForecastModel:
    """Train on all but the last year, report errors on that year, then refit on everything."""
    pairs = build_dataset(days)
    if len(pairs) < 2 * TEST_DAYS:
        raise ValueError(f"need at least two years of weather history (have {len(pairs)} days)")
    train_pairs, test_pairs = pairs[:-TEST_DAYS], pairs[-TEST_DAYS:]
    trial = _fit(train_pairs, latitude, longitude, [t for _, t in train_pairs])
    metrics = evaluate(trial, test_pairs)
    model = _fit(pairs, latitude, longitude, days)
    model.metrics = metrics
    return model
