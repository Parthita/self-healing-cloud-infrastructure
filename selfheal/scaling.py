"""Decide whether added pods have been idle long enough to be removed."""
from __future__ import annotations

import requests

from .collector import query_prometheus
from .config import CPU_LIMIT_CORES

WINDOW = "5m"
STEP_SECONDS = 15
MIN_SAMPLES = 18  # Of the 20 in the window: pods and data must cover nearly all of it.
CPU_IDLE_CORES = CPU_LIMIT_CORES * 0.5  # One pod can take this with room to spare.
BUSY_REQUESTS_PER_SECOND = 4  # The level the scale-out rule calls high traffic.

_OVER = f"[{WINDOW}:{STEP_SECONDS}s]"
CPU_PEAK = ('max_over_time(sum(rate(container_cpu_usage_seconds_total{namespace="default",'
            f'pod=~"demo-app-.*",container!="POD",container!=""}}[1m])){_OVER})')
# User requests only: health probes and scrapes grow with the number of pods.
TRAFFIC_PEAK = f'max_over_time(sum(rate(demo_requests_total{{route="/work"}}[1m])){_OVER})'
SCALED_SAMPLES = ('count_over_time((sum(kube_deployment_status_replicas_available{namespace="default",'
                  f'deployment="demo-app"}}) > 1){_OVER})')


def sustained_low_load() -> list[str] | None:
    """Evidence of low load across the whole window, or None when unproven."""
    try:
        cpu, traffic, samples = (query_prometheus(query) for query in (CPU_PEAK, TRAFFIC_PEAK, SCALED_SAMPLES))
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None
    if cpu is None or traffic is None or samples is None or samples < MIN_SAMPLES:
        return None
    if cpu >= CPU_IDLE_CORES or traffic >= BUSY_REQUESTS_PER_SECOND:
        return None
    return [f"peak_total_cpu_cores_{WINDOW}={cpu:.3f}", f"peak_requests_per_second_{WINDOW}={traffic:.2f}"]
