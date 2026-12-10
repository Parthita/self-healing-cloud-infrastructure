import time

from .collector import query_prometheus
from .config import MEMORY_ALERT_RATIO, MEMORY_LIMIT_BYTES


def verify_recovery(baseline: dict | None = None, timeout_seconds=150, interval_seconds=5):
    baseline = baseline or {}
    deadline = time.monotonic() + timeout_seconds
    last = None
    while time.monotonic() < deadline:
        value = query_prometheus('sum(rate(demo_requests_total{status=~"5.."}[1m]))')
        memory = query_prometheus('sum(container_memory_working_set_bytes{namespace="default",pod=~"demo-app-.*",container!="POD",container!=""})')
        good = query_prometheus('sum(rate(demo_requests_total{status=~"2.."}[1m]))')
        # Prometheus omits the 5xx series when no errors have ever been seen;
        # that is healthy zero traffic, not missing verification evidence.
        value = 0.0 if value is None else value
        last = {"http_5xx_per_second": value, "memory_bytes": memory, "http_2xx_per_second": good}
        has_success_traffic = good is not None and good > 0
        # Below the alert threshold and at most half of what triggered the action.
        errors_recovered = value <= max(0.01, min(0.09, float(baseline.get("http_5xx_per_second", 0)) * 0.5))
        # Memory has to drop only if it was the problem; a healthy pod need not shrink.
        was_high = float(baseline.get("memory_bytes") or 0) >= MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO
        memory_recovered = not was_high or (memory is not None and memory < MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO)
        if has_success_traffic and errors_recovered and memory_recovered:
            return {"verified": True, "status": "healthy", **last}
        time.sleep(interval_seconds)
    return {"verified": False, "status": "unresolved", "reason": "Post-action telemetry did not demonstrate recovery before timeout", "last_observation": last}
