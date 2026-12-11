"""Do the metrics look abnormal? A small model trained on the public RCAEval dataset.

It warns only. It never creates an incident and never triggers an action. It was
trained in Google Colab (see notebooks/train_anomaly_model.py) and is stored as
five weights in anomaly_model.json, so nothing is unpickled at run time.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import requests

from .collector import QUERIES
from .config import PROMETHEUS_TIMEOUT, PROMETHEUS_URL

MODEL = json.loads((Path(__file__).with_name("anomaly_model.json")).read_text(encoding="utf-8"))
METRICS = ("cpu_cores", "memory_bytes", "http_requests_per_second", "request_latency_p95_seconds", "http_5xx_per_second")
HISTORY_SECONDS = 600
RECENT_SECONDS = 60  # Not part of "normal": a fault may be starting.
MIN_BASELINE_SAMPLES = 24  # Two minutes at one sample every five seconds.


def score(now: dict, normal: dict) -> float:
    """Probability that ``now`` is abnormal compared with the service's own ``normal`` level."""
    cpu, memory, rps, latency, errors = (now.get(name) for name in METRICS)
    latency = normal["request_latency_p95_seconds"] if latency is None else latency
    ratios = [
        np.log((cpu + 0.02) / (normal["cpu_cores"] + 0.02)),
        np.log((memory + 1e6) / (normal["memory_bytes"] + 1e6)),
        np.log((rps + 0.5) / (normal["http_requests_per_second"] + 0.5)),
        np.log((latency + 0.005) / (normal["request_latency_p95_seconds"] + 0.005)),
        min(1.0, max(0.0, (errors or 0.0) / (rps + 0.1))),
    ]
    total = float(np.dot(np.clip(ratios, -5, 5), MODEL["coefficients"])) + MODEL["intercept"]
    return float(1 / (1 + np.exp(-total)))


def assess(series: dict, now: float) -> dict | None:
    """Score the newest sample against the median of the older ones; None without enough history."""
    normal, latest = {}, {}
    for name in METRICS:
        points = series.get(name) or {}
        older = [value for stamp, value in points.items() if stamp <= now - RECENT_SECONDS and np.isfinite(value)]
        newest = [value for stamp, value in sorted(points.items()) if stamp > now - 15 and np.isfinite(value)]
        if name != "http_5xx_per_second" and len(older) < MIN_BASELINE_SAMPLES:
            return None
        normal[name] = float(np.median(older)) if older else 0.0
        latest[name] = newest[-1] if newest else None
    if any(latest[name] is None for name in METRICS[:3]):
        return None
    probability = score(latest, normal)
    return {"score": round(probability, 3), "abnormal": probability >= MODEL["threshold"]}


def live_assessment() -> dict | None:
    """Assess from Prometheus; unavailable data simply means no opinion."""
    now = time.time()
    series = {}
    try:
        for name in METRICS:
            response = requests.get(
                f"{PROMETHEUS_URL}/api/v1/query_range",
                params={"query": QUERIES[name], "start": now - HISTORY_SECONDS, "end": now, "step": 5},
                timeout=PROMETHEUS_TIMEOUT,
            )
            response.raise_for_status()
            result = response.json()["data"]["result"]
            series[name] = {float(t): float(v) for t, v in result[0]["values"]} if result else {}
        return assess(series, now)
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
        return None
