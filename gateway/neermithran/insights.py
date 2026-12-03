"""Weather history, the offline forecast model and the water-savings report.

- Downloads observed weather history for the farm's location while the
  internet is available (once, then small top-ups every 12 hours).
- Trains the local forecast model from that history, and retrains when new
  history arrives or the farm location changes.
- Predicts tomorrow's weather offline from the field nodes' DHT11 readings
  when no forecast is available.
- Builds the water-savings report (timer vs fixed vs dynamic threshold).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timedelta
from typing import Callable

from . import backtest
from .db import Database
from .forecast_model import ForecastModel, train
from .history import download_window, fetch_history

log = logging.getLogger(__name__)

HISTORY_CHECK_S = 12 * 3600
MODEL_KEY = "forecast_model"
MIN_LOCAL_READINGS = 6


class Insights:
    def __init__(self, db: Database, get_location: Callable[[], dict], on_event: Callable[[str, str], None]) -> None:
        self.db = db
        self.get_location = get_location
        self.on_event = on_event  # (level, message)
        self.training = False
        self.downloading = False
        self.last_check = 0.0
        self.last_error: str | None = None
        self._model: ForecastModel | None = None
        stored = db.get_setting(MODEL_KEY)
        if stored:
            try:
                self._model = ForecastModel.from_dict(stored)
            except (TypeError, KeyError):
                log.warning("stored forecast model is from an older version; it will be retrained")

    # ---- model -------------------------------------------------------------------
    @property
    def model(self) -> ForecastModel | None:
        """The model, if it was trained for the current farm location."""
        m = self._model
        loc = self.get_location()
        if m and round(m.latitude, 2) == round(loc["latitude"], 2) and round(m.longitude, 2) == round(loc["longitude"], 2):
            return m
        return None

    def history(self) -> list[dict]:
        loc = self.get_location()
        return self.db.load_history(loc["latitude"], loc["longitude"])

    async def update(self, force: bool = False, client=None) -> bool:
        """Top up the weather history and retrain the model if needed.

        Returns True if anything changed. Never raises: errors are kept in
        ``last_error`` (no internet is a normal situation).
        """
        now = time.time()
        if self.downloading or (not force and now - self.last_check < HISTORY_CHECK_S):
            return False
        self.last_check = now
        loc = self.get_location()
        _, last, _ = self.db.history_range(loc["latitude"], loc["longitude"])
        window = download_window(last, date.today())
        added = 0
        if window:
            self.downloading = True
            try:
                days = await fetch_history(loc["latitude"], loc["longitude"], *window, client=client)
                added = self.db.save_history(loc["latitude"], loc["longitude"], days)
                self.last_error = None
                if added:
                    log.info("weather history: %d new days for %s", added, loc["name"])
            except Exception as exc:  # network or archive errors
                self.last_error = f"history download failed: {exc or exc.__class__.__name__}"
                log.warning(self.last_error)
            finally:
                self.downloading = False

        if added or (self.model is None and not self.training):
            return await self.retrain() or bool(added)
        return bool(added)

    async def retrain(self) -> bool:
        history = self.history()
        if self.training or len(history) < 2 * 365 + 2:
            return False
        loc = self.get_location()
        self.training = True
        try:
            model = await asyncio.to_thread(train, history, loc["latitude"], loc["longitude"])
        except ValueError as exc:
            self.last_error = str(exc)
            return False
        finally:
            self.training = False
        self._model = model
        self.db.set_setting(MODEL_KEY, model.to_dict())
        m = model.metrics
        self.on_event(
            "info",
            f"Offline forecast model trained on {model.samples} days: evaporation error "
            f"{m['et0_mae']} mm (seasonal average {m['et0_mae_seasonal']} mm), rain right "
            f"{m['rain_accuracy']:.0f}% of days (seasonal average {m['rain_accuracy_seasonal']:.0f}%)",
        )
        return True

    # ---- offline prediction ---------------------------------------------------------
    def local_observations(self, now: float) -> tuple[dict | None, dict | None]:
        """Today's and yesterday's temperature/humidity from real field nodes."""

        def window(start: float, end: float) -> dict | None:
            temps: list[float] = []
            hums: list[float] = []
            for node in self.db.list_nodes():
                if node["simulated"] or "DHT" not in (node["capabilities"] or ""):
                    continue
                for r in self.db.readings_since(node["id"], start, max_points=2000):
                    if r["ts"] > end:
                        break
                    if r["temperature"] is not None and r["humidity"] is not None:
                        temps.append(r["temperature"])
                        hums.append(r["humidity"])
            if len(temps) < MIN_LOCAL_READINGS:
                return None
            return {
                "temp_max": max(temps),
                "temp_min": min(temps),
                "temp_mean": sum(temps) / len(temps),
                "humidity": sum(hums) / len(hums),
            }

        return window(now - 86400, now), window(now - 2 * 86400, now - 86400)

    def predict_tomorrow(self, now: float | None = None) -> dict | None:
        model = self.model
        if model is None:
            return None
        now = now or time.time()
        target = datetime.fromtimestamp(now).date() + timedelta(days=1)
        today, yesterday = self.local_observations(now)
        return model.predict(target, today, yesterday)

    # ---- reports ---------------------------------------------------------------------
    def status(self) -> dict:
        loc = self.get_location()
        first, last, count = self.db.history_range(loc["latitude"], loc["longitude"])
        model = self.model
        return {
            "history": {"first": first, "last": last, "days": count},
            "downloading": self.downloading,
            "training": self.training,
            "last_error": self.last_error,
            "model": None if model is None else {
                "trained_at": model.trained_at,
                "samples": model.samples,
                "history_start": model.history_start,
                "history_end": model.history_end,
                "metrics": model.metrics,
            },
        }

    def water_report(self, base: float, months: int = 12, area_acres: float = 1.0) -> dict | None:
        history = self.history()
        if len(history) < 60:
            return None
        # Whole calendar months: the `months` months up to the latest stored day.
        end = date.fromisoformat(history[-1]["date"])
        month_index = end.year * 12 + end.month - 1 - (months - 1)
        start = date(month_index // 12, month_index % 12 + 1, 1).isoformat()
        days = [d for d in history if d["date"] >= start]
        model = backtest.FieldModel(area_m2=area_acres * backtest.ACRE_M2)
        return backtest.compare(days, base, model, need_from=history)
