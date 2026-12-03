import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx

from neermithran.db import Database
from neermithran.weather import WeatherService, normalise_days

LOCATION = {"name": "Test farm", "latitude": 8.71, "longitude": 77.75}


def make_payload(start: datetime) -> dict:
    dates = [(start + timedelta(days=i)).date().isoformat() for i in range(3)]
    return {
        "utc_offset_seconds": 0,
        "current": {"temperature_2m": 30, "relative_humidity_2m": 60, "weather_code": 1},
        "daily": {
            "time": dates,
            "weather_code": [1, 63, 3],
            "temperature_2m_max": [31, 29, 33],
            "precipitation_sum": [0, 12, 0],
            "precipitation_probability_max": [10, 90, 5],
            "et0_fao_evapotranspiration": [4.5, 2.1, 5.2],
        },
    }


def service_with(handler) -> tuple[WeatherService, httpx.AsyncClient]:
    db = Database(":memory:")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return WeatherService(db, lambda: LOCATION), client


def test_normalise_days_fills_missing_keys():
    days = normalise_days(make_payload(datetime(2026, 12, 4, tzinfo=timezone.utc)))
    assert days[1]["rain_mm"] == 12
    assert days[1]["condition"] == "Rain"
    assert days[1]["wind_max"] is None


def test_live_then_cached_when_offline():
    payload = make_payload(datetime.now(timezone.utc))
    online = {"up": True}

    def handler(request):
        if not online["up"]:
            raise httpx.ConnectError("no internet")
        return httpx.Response(200, json=payload)

    service, client = service_with(handler)
    assert asyncio.run(service.refresh(client))
    snap = service.snapshot()
    assert snap["source"] == "live"
    assert snap["tomorrow"]["rain_mm"] == 12

    online["up"] = False
    assert not asyncio.run(service.refresh(client))
    snap = service.snapshot()
    assert snap["source"] == "cached"
    assert snap["online"] is False
    assert snap["tomorrow"]["rain_prob"] == 90


def test_static_when_cache_too_old():
    payload = make_payload(datetime.now(timezone.utc) - timedelta(days=5))
    service, client = service_with(lambda r: httpx.Response(200, json=payload))
    asyncio.run(service.refresh(client))
    assert service.snapshot()["source"] == "static"


def test_static_without_any_forecast():
    service, _ = service_with(lambda r: httpx.Response(500))
    snap = service.snapshot(now=time.time())
    assert snap["source"] == "static"
    assert snap["tomorrow"] is None


def test_local_prediction_when_no_forecast():
    db = Database(":memory:")
    loc = {"name": "Farm", "latitude": 8.7, "longitude": 77.7}
    prediction = {"date": "2026-12-05", "et0": 3.5, "rain_mm": 10.0, "rain_prob": 60, "condition": "Local prediction"}
    service = WeatherService(db, lambda: loc, lambda now: prediction)
    snap = service.snapshot()
    assert snap["source"] == "predicted"
    assert snap["tomorrow"] == prediction

    service.predictor = lambda now: None
    assert service.snapshot()["source"] == "static"
