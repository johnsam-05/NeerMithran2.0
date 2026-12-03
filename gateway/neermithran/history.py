"""Observed daily weather history from the Open-Meteo archive (free, no key).

The gateway keeps several years of history for the farm's location. It is
downloaded once while the internet is available and topped up every few days,
then used offline for:

- the water-savings report (replaying past seasons with fixed vs dynamic
  thresholds), and
- training the local forecast model used when no forecast is available.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

import httpx

log = logging.getLogger(__name__)

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DEFAULT_YEARS = 6
# The archive lags real time by a few days.
ARCHIVE_DELAY_DAYS = 5

HISTORY_VARS = {
    "temperature_2m_max": "temp_max",
    "temperature_2m_min": "temp_min",
    "temperature_2m_mean": "temp_mean",
    "relative_humidity_2m_mean": "humidity_mean",
    "precipitation_sum": "rain_mm",
    "et0_fao_evapotranspiration": "et0",
    "wind_speed_10m_max": "wind_max",
    "weather_code": "weather_code",
}


def parse_archive(payload: dict) -> list[dict]:
    daily = payload.get("daily") or {}
    dates = daily.get("time") or []
    days = []
    for i, day in enumerate(dates):
        row = {"date": day}
        for source, name in HISTORY_VARS.items():
            values = daily.get(source) or []
            row[name] = values[i] if i < len(values) else None
        # Skip days the archive hasn't filled in yet.
        if row["et0"] is None or row["rain_mm"] is None:
            continue
        days.append(row)
    return days


async def fetch_history(
    latitude: float,
    longitude: float,
    start: date,
    end: date,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    own = client is None
    client = client or httpx.AsyncClient(timeout=60)
    try:
        resp = await client.get(
            ARCHIVE_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "daily": ",".join(HISTORY_VARS),
                "timezone": "auto",
            },
        )
        resp.raise_for_status()
        return parse_archive(resp.json())
    finally:
        if own:
            await client.aclose()


def download_window(last_stored: str | None, today: date, years: int = DEFAULT_YEARS) -> tuple[date, date] | None:
    """Which dates to request: everything if empty, otherwise only what is new."""
    end = today - timedelta(days=ARCHIVE_DELAY_DAYS)
    if last_stored is None:
        start = end.replace(year=end.year - years) + timedelta(days=1)
    else:
        start = date.fromisoformat(last_stored) + timedelta(days=1)
    if start > end:
        return None
    return start, end
