"""One definition of a healthy telemetry sample, shared by labeling and reporting."""
from __future__ import annotations

import pandas as pd

from .config import CPU_LIMIT_CORES, MEMORY_ALERT_RATIO, MEMORY_LIMIT_BYTES

HEALTH_COLUMNS = {"cpu_cores", "memory_bytes", "http_requests_per_second"}
HEALTHY_STREAK = 3


def is_healthy(sample) -> bool:
    """Missing CPU, memory or traffic is never treated as healthy.

    Restart counts are ignored: they stay raised for five minutes after recovery.
    An absent 5xx or latency series means nothing to report.
    """
    cpu, memory = sample.get("cpu_cores"), sample.get("memory_bytes")
    traffic = sample.get("http_requests_per_second")
    if pd.isna(cpu) or pd.isna(memory) or pd.isna(traffic) or traffic <= 0:
        return False
    errors = sample.get("http_5xx_per_second")
    latency = sample.get("request_latency_p95_seconds")
    return bool(
        cpu < CPU_LIMIT_CORES * 0.9
        and memory < MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO
        and (pd.isna(errors) or errors < 0.1)
        and (pd.isna(latency) or latency < 1)
    )


def recovered_at(samples: list[tuple], not_before) -> pd.Timestamp | None:
    """Start of the first run of healthy samples at or after ``not_before``."""
    streak: list = []
    for timestamp, healthy in samples:
        streak = [*streak, timestamp] if healthy and timestamp >= not_before else []
        if len(streak) == HEALTHY_STREAK:
            return streak[0]
    return None
