import argparse
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

from .config import PROMETHEUS_TIMEOUT, PROMETHEUS_URL

# Keep query names explicit and validate them against the local Prometheus UI.
QUERIES = {
    "cpu_cores": 'max(sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="default",pod=~"demo-app-.*",container!="POD",container!=""}[1m])))',
    "memory_bytes": 'max(sum by (pod) (container_memory_working_set_bytes{namespace="default",pod=~"demo-app-.*",container!="POD",container!=""}))',
    "pod_restarts": 'sum(increase(kube_pod_container_status_restarts_total{namespace="default",pod=~"demo-app-.*"}[5m]))',
    "http_requests_per_second": 'sum(rate(demo_requests_total[1m]))',
    "http_5xx_per_second": 'sum(rate(demo_requests_total{status=~"5.."}[1m]))',
    "request_latency_p95_seconds": 'histogram_quantile(0.95, sum by (le) (rate(demo_request_duration_seconds_bucket[1m])))',
}

def query_prometheus(query: str) -> float | None:
    response = requests.get(
        f"{PROMETHEUS_URL}/api/v1/query",
        params={"query": query},
        timeout=PROMETHEUS_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("data", {}).get("result", [])
    if not results:
        return None
    return float(results[0]["value"][1])

def collect(duration: int, interval: int, label: str, experiment_id: str, output: str):
    rows = []
    end = time.monotonic() + duration
    while time.monotonic() < end:
        row = {
            "timestamp": datetime.now(UTC).isoformat(),
            "fault_label": label,
            "experiment_id": experiment_id,
        }
        for name, query in QUERIES.items():
            try:
                row[name] = query_prometheus(query)
            except (requests.RequestException, ValueError, KeyError, TypeError):
                row[name] = None
        rows.append(row)
        time.sleep(interval)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(path, mode="a", header=not path.exists(), index=False)
    print(f"Wrote {len(rows)} samples to {path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=300)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--label", default="normal")
    parser.add_argument("--experiment-id", default="manual-run")
    parser.add_argument("--output", default="data/telemetry.csv")
    args = parser.parse_args()
    collect(args.duration, args.interval, args.label, args.experiment_id, args.output)
