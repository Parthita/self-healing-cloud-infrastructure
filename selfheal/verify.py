import time

from .collector import query_prometheus


def verify_recovery(baseline: dict | None = None, timeout_seconds=90, interval_seconds=5):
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
        errors_recovered = value <= max(0.01, float(baseline.get("http_5xx_per_second", 0)) * 0.5)
        memory_recovered = baseline.get("memory_bytes") is None or memory is None or memory < baseline["memory_bytes"]
        if has_success_traffic and errors_recovered and memory_recovered:
            return {"verified": True, "status": "healthy", **last}
        time.sleep(interval_seconds)
    return {"verified": False, "status": "unresolved", "reason": "Post-action telemetry did not demonstrate recovery before timeout", "last_observation": last}
