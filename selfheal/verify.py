import time

from .collector import QUERIES, query_prometheus
from .config import CPU_LIMIT_CORES, MEMORY_ALERT_RATIO, MEMORY_LIMIT_BYTES


def verify_recovery(baseline: dict | None = None, timeout_seconds=200, interval_seconds=5, settle_seconds=0):
    baseline = baseline or {}
    time.sleep(settle_seconds)
    deadline = time.monotonic() + timeout_seconds
    last = None
    healthy_in_a_row = 0
    while time.monotonic() < deadline:
        value = query_prometheus('sum(rate(demo_requests_total{status=~"5.."}[1m]))')
        memory = query_prometheus(QUERIES["memory_bytes"])
        # User requests only, over a short window; health probes would hide an outage.
        good = query_prometheus('sum(rate(demo_requests_total{route="/work",status=~"2.."}[30s]))')
        available = query_prometheus('sum(kube_deployment_status_replicas_available{namespace="default",deployment="demo-app"})')
        # Prometheus omits the 5xx series when no errors have ever been seen;
        # that is healthy zero traffic, not missing verification evidence.
        value = 0.0 if value is None else value
        last = {"http_5xx_per_second": value, "memory_bytes": memory, "http_2xx_per_second": good}
        has_success_traffic = good is not None and good > 0.1 and available != 0
        # Below the alert threshold and at most half of what triggered the action.
        errors_recovered = value <= max(0.01, min(0.09, float(baseline.get("http_5xx_per_second", 0)) * 0.5))
        # Memory has to drop only if it was the problem; a healthy pod need not shrink.
        was_high = float(baseline.get("memory_bytes") or 0) >= MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO
        memory_recovered = not was_high or (memory is not None and memory < MEMORY_LIMIT_BYTES * MEMORY_ALERT_RATIO)
        cpu_recovered = True
        if float(baseline.get("cpu_cores") or 0) >= CPU_LIMIT_CORES * 0.9:
            cpu = query_prometheus(QUERIES["cpu_cores"])
            cpu_recovered = cpu is not None and cpu < CPU_LIMIT_CORES * 0.9
        healthy = has_success_traffic and errors_recovered and memory_recovered and cpu_recovered
        healthy_in_a_row = healthy_in_a_row + 1 if healthy else 0
        if healthy_in_a_row >= 2:
            return {"verified": True, "status": "healthy", **last}
        time.sleep(interval_seconds)
    return {"verified": False, "status": "unresolved", "reason": "Post-action telemetry did not demonstrate recovery before timeout", "last_observation": last}
