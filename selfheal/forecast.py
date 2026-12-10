"""Short-range memory forecast from the recent trend.

This is a straight-line fit, not a trained model. It answers one question: if
memory keeps rising as it has, how long until the alert threshold?
"""
from __future__ import annotations

import time

import numpy as np
import requests

from .collector import QUERIES
from .config import (
    MEMORY_ALERT_RATIO,
    MEMORY_LIMIT_BYTES,
    PROMETHEUS_TIMEOUT,
    PROMETHEUS_URL,
)

WINDOW_SECONDS = 120
WARN_SECONDS = 240  # Raise a warning inside this horizon.
ACT_SECONDS = 60  # Inside this one, acting early is justified.
MIN_GROWTH_BYTES = 30 * 1024 * 1024
MIN_FIT = 0.8


def estimate(points: list[tuple[float, float]], threshold: float = MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO) -> dict | None:
    """Return the forecast for a sustained rise, or None when there is no clear trend."""
    if len(points) < 6:
        return None
    times, values = np.array(points, dtype=float).T
    # A single jump is not a trend: require real growth over several levels.
    levels = len(np.unique(np.round(values / (8 * 1024 * 1024))))
    if values[-1] - values.min() < MIN_GROWTH_BYTES or levels < 3 or values[-1] >= threshold:
        return None
    slope, intercept = np.polyfit(times - times[0], values, 1)
    spread = float(((values - values.mean()) ** 2).sum())
    fit = 1 - float(((values - (slope * (times - times[0]) + intercept)) ** 2).sum()) / spread
    if slope <= 0 or fit < MIN_FIT:
        return None
    seconds = (threshold - values[-1]) / slope
    if seconds > WARN_SECONDS:
        return None
    # Rounded to ten seconds: a straight line is no more precise than that.
    return {"seconds_to_threshold": max(10, int(round(seconds / 10) * 10)), "growth_mb_per_second": round(slope / 1048576, 2)}


def memory_forecast() -> dict | None:
    """Forecast from Prometheus; unavailable data simply means no forecast."""
    now = time.time()
    try:
        response = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={"query": QUERIES["memory_bytes"], "start": now - WINDOW_SECONDS, "end": now, "step": 10},
            timeout=PROMETHEUS_TIMEOUT,
        )
        response.raise_for_status()
        result = response.json()["data"]["result"]
        return estimate([(float(t), float(v)) for t, v in result[0]["values"]]) if result else None
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
        return None
