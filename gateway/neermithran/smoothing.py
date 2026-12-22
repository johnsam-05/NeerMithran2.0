"""Noise filtering for raw sensor values.

Cheap soil sensors and the HC-SR04 jump around between readings (a soil
sensor can swing ±10 % in a few seconds, and the ultrasonic sometimes misses
an echo). A short running median removes single spikes and dropouts without
lagging much behind real changes, so both the charts and the pump decisions
follow the actual trend.

Three readings is the smallest window that still drops a single spike; a
real change shows after two new readings (about 4 s at a 2 s report rate).
"""

from __future__ import annotations

from collections import deque
from statistics import median

WINDOW = 3


class MedianFilter:
    """Running median of the last few valid values, per key (node + sensor)."""

    def __init__(self, window: int = WINDOW) -> None:
        self.window = window
        self._values: dict[str, deque[float]] = {}
        self._missing: dict[str, int] = {}

    def add(self, key: str, value: float | None) -> float | None:
        """Record a value (None = missing) and return the filtered value.

        Short dropouts are bridged by the recent readings; after a full
        window of missing values the result is None.
        """
        values = self._values.setdefault(key, deque(maxlen=self.window))
        if value is None:
            self._missing[key] = self._missing.get(key, 0) + 1
            if self._missing[key] >= self.window:
                values.clear()
        else:
            self._missing[key] = 0
            values.append(value)
        return median(values) if values else None

    def full(self, key: str) -> bool:
        """True once the window holds enough values to outvote one bad one."""
        return len(self._values.get(key, ())) >= self.window

    def current(self, key: str) -> float | None:
        values = self._values.get(key)
        return median(values) if values else None
