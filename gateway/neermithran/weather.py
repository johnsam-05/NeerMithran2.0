"""Weather forecast from Open-Meteo (free, no API key) with offline cache.

Fallback order used by the decision engine:
  1. live     — fetched recently and the internet is reachable
  2. cached   — internet is down, but a stored forecast still covers tomorrow
  3. predicted — no usable forecast; the local model predicts tomorrow from
     the field sensors and the season (see forecast_model.py)
  4. static   — no forecast and no model yet; the crop base threshold is used
     unchanged
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

import httpx

from .db import Database

log = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
LIVE_MAX_AGE_S = 3 * 3600

DAILY_VARS = [
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "precipitation_probability_max",
    "et0_fao_evapotranspiration",
    "wind_speed_10m_max",
    "relative_humidity_2m_mean",
]
CURRENT_VARS = ["temperature_2m", "relative_humidity_2m", "weather_code", "wind_speed_10m"]

WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    80: "Rain showers",
    81: "Rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with hail",
}


def describe_code(code: int | None) -> str:
    if code is None:
        return "Unknown"
    return WMO_CODES.get(int(code), "Unsettled")


def normalise_days(payload: dict) -> list[dict]:
    daily = payload.get("daily") or {}
    dates = daily.get("time") or []

    def pick(key: str, i: int):
        values = daily.get(key) or []
        return values[i] if i < len(values) else None

    days = []
    for i, date in enumerate(dates):
        code = pick("weather_code", i)
        days.append(
            {
                "date": date,
                "condition": describe_code(code),
                "weather_code": code,
                "temp_max": pick("temperature_2m_max", i),
                "temp_min": pick("temperature_2m_min", i),
                "rain_mm": pick("precipitation_sum", i),
                "rain_prob": pick("precipitation_probability_max", i),
                "et0": pick("et0_fao_evapotranspiration", i),
                "wind_max": pick("wind_speed_10m_max", i),
                "humidity_mean": pick("relative_humidity_2m_mean", i),
            }
        )
    return days


def local_date(payload: dict, now: float | None = None, days_ahead: int = 0) -> str:
    offset = timedelta(seconds=payload.get("utc_offset_seconds") or 0)
    moment = datetime.fromtimestamp(now or time.time(), tz=timezone.utc) + offset
    return (moment + timedelta(days=days_ahead)).date().isoformat()


async def geocode(query: str, client: httpx.AsyncClient | None = None) -> list[dict]:
    """Search place names (needs internet)."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=10)
    try:
        resp = await client.get(GEOCODE_URL, params={"name": query, "count": 8})
        resp.raise_for_status()
        results = resp.json().get("results") or []
    finally:
        if own:
            await client.aclose()
    return [
        {
            "name": ", ".join(p for p in (r.get("name"), r.get("admin1"), r.get("country")) if p),
            "latitude": r["latitude"],
            "longitude": r["longitude"],
        }
        for r in results
    ]


class WeatherService:
    def __init__(
        self,
        db: Database,
        get_location: Callable[[], dict],
        predictor: Callable[[float], dict | None] | None = None,
    ) -> None:
        self.db = db
        self.get_location = get_location
        self.predictor = predictor
        self.last_attempt: float | None = None
        self.last_success: float | None = None
        self.last_error: str | None = None

    @property
    def online(self) -> bool:
        return self.last_success is not None and (
            self.last_attempt is None or self.last_success >= self.last_attempt
        )

    async def refresh(self, client: httpx.AsyncClient | None = None) -> bool:
        loc = self.get_location()
        params = {
            "latitude": loc["latitude"],
            "longitude": loc["longitude"],
            "daily": ",".join(DAILY_VARS),
            "current": ",".join(CURRENT_VARS),
            "timezone": "auto",
            "forecast_days": 7,
        }
        self.last_attempt = time.time()
        own = client is None
        client = client or httpx.AsyncClient(timeout=15)
        try:
            resp = await client.get(FORECAST_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
            if "daily" not in payload:
                raise ValueError("forecast response has no daily data")
        except (httpx.HTTPError, ValueError) as exc:
            self.last_error = str(exc) or exc.__class__.__name__
            log.warning("weather refresh failed: %s", self.last_error)
            return False
        finally:
            if own:
                await client.aclose()

        self.db.add_forecast(loc["latitude"], loc["longitude"], payload)
        self.last_success = time.time()
        self.last_error = None
        log.info("weather refreshed for %s", loc["name"])
        return True

    def snapshot(self, now: float | None = None) -> dict:
        """Everything the dashboard and decision engine need about weather."""
        now = now or time.time()
        loc = self.get_location()
        stored = self.db.latest_forecast(loc["latitude"], loc["longitude"])
        base = {
            "location": loc,
            "online": self.online,
            "last_error": self.last_error,
            "fetched_at": None,
            "age_s": None,
            "current": None,
            "today": None,
            "tomorrow": None,
            "days": [],
        }
        if not stored:
            return self._predicted(base, now)

        payload = stored["payload"]
        days = normalise_days(payload)
        by_date = {d["date"]: d for d in days}
        tomorrow = by_date.get(local_date(payload, now, 1))
        today = by_date.get(local_date(payload, now, 0))
        age = now - stored["fetched_at"]

        if tomorrow is None:
            return self._predicted(
                {**base, "fetched_at": stored["fetched_at"], "age_s": round(age), "today": today,
                 "days": [d for d in days if d["date"] >= local_date(payload, now, 0)]},
                now,
            )
        if self.online and age <= LIVE_MAX_AGE_S:
            source = "live"
        else:
            source = "cached"

        current = payload.get("current")
        if current and age <= LIVE_MAX_AGE_S:
            current = {
                "temperature": current.get("temperature_2m"),
                "humidity": current.get("relative_humidity_2m"),
                "wind": current.get("wind_speed_10m"),
                "condition": describe_code(current.get("weather_code")),
            }
        else:
            current = None

        return {
            **base,
            "source": source,
            "prediction": None,
            "fetched_at": stored["fetched_at"],
            "age_s": round(age),
            "current": current,
            "today": today,
            "tomorrow": tomorrow,
            "days": [d for d in days if d["date"] >= local_date(payload, now, 0)],
        }

    def _predicted(self, base: dict, now: float) -> dict:
        """No forecast covers tomorrow: use the local model if there is one."""
        prediction = self.predictor(now) if self.predictor else None
        if prediction is None:
            return {**base, "source": "static", "prediction": None}
        return {**base, "source": "predicted", "tomorrow": prediction, "prediction": prediction}
