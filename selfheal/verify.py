import time
from .collector import query_prometheus

def verify_recovery(timeout_seconds=60, interval_seconds=5):
    # Starter verifier: require a successful Prometheus query and low 5xx rate.
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        value = query_prometheus('sum(rate(demo_requests_total{status=~"5.."}[1m]))')
        if value is not None and value < 0.1:
            return {"verified": True, "http_5xx_per_second": value}
        time.sleep(interval_seconds)
    return {"verified": False, "reason": "Timed out or telemetry unavailable"}
