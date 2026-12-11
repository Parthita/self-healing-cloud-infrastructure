"""Generate clearly labeled synthetic telemetry for dashboard/model demos.

This simulator does not contact Kubernetes or Prometheus. Its output must not
be described as collected telemetry or used as real-cluster validation.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

FAULTS = ["memory-leak", "http-5xx", "memory-pressure", "pod-crash", "traffic-spike"]
METRICS = [
    "cpu_cores",
    "memory_bytes",
    "pod_restarts",
    "http_requests_per_second",
    "http_5xx_per_second",
    "request_latency_p95_seconds",
]
FIELDS = ["timestamp", "experiment_id", "fault_label", "data_origin", "is_synthetic", *METRICS]


def generate(output: str, rows: int, days: float, seed: int) -> dict:
    if rows < 100 or days <= 0:
        raise ValueError("rows must be at least 100 and days must be positive")

    rng = np.random.default_rng(seed)
    end = datetime.now(UTC).replace(microsecond=0)
    start = end - timedelta(days=days)
    interval = (end - start).total_seconds() / (rows - 1)
    timestamps = [start + timedelta(seconds=i * interval) for i in range(rows)]

    event_count = len(FAULTS) * 6
    event_rows = max(6, round(30 * 60 / interval))
    active_rows = max(3, round(event_rows * 0.8))
    events = []
    occupied_until = 0
    for event_index in range(event_count):
        center = round((event_index + 0.5) * rows / event_count)
        jitter = int(rng.integers(-max(1, round(rows / event_count * 0.07)), max(2, round(rows / event_count * 0.07))))
        event_start = max(occupied_until, center + jitter)
        event_end = min(rows, event_start + event_rows)
        if event_end - event_start < 5:
            break
        fault = FAULTS[event_index % len(FAULTS)]
        events.append({
            "experiment_id": f"synthetic-{fault}-{event_index // len(FAULTS) + 1:02d}",
            "fault": fault,
            "start_index": event_start,
            "fault_end_index": min(event_end, event_start + active_rows),
            "recovery_end_index": event_end,
        })
        occupied_until = event_end + 2

    event_at: dict[int, tuple[dict, int]] = {}
    for event in events:
        for index in range(event["start_index"], event["recovery_end_index"]):
            event_at[index] = (event, index - event["start_index"])

    samples = []
    previous_normal_id = 0
    in_normal = False
    for index, timestamp in enumerate(timestamps):
        event_info = event_at.get(index)
        if event_info is None:
            if not in_normal:
                previous_normal_id += 1
                in_normal = True
            experiment_id = f"synthetic-control-{previous_normal_id:03d}"
            label = "normal"
            phase = 0.0
        else:
            event, offset = event_info
            experiment_id = event["experiment_id"]
            label = event["fault"]
            phase = min(1.0, offset / max(1, event["fault_end_index"] - event["start_index"] - 1))
            in_normal = False

        hour = timestamp.hour + timestamp.minute / 60
        daily = np.sin(2 * np.pi * (hour - 8) / 24)
        requests = max(0.2, 2.5 + 0.3 * daily + rng.normal(0, 0.12))
        cpu = max(0.002, 0.007 + 0.002 * (requests - 2.5) + rng.normal(0, 0.001))
        memory = max(35_000_000, 40_000_000 + 1_500_000 * daily + rng.normal(0, 500_000))
        restarts = 0.0
        errors = 0.0
        latency = max(0.002, 0.0048 + max(0, requests - 2.5) * 0.001 + rng.normal(0, 0.0004))

        if event_info:
            event, offset = event_info
            recovering = index >= event["fault_end_index"]
            severity = 0.3 if recovering else min(1.0, 0.25 + phase * 0.75)
            if event["fault"] == "memory-leak":
                memory += severity * 145_000_000
                latency += severity * 0.015
            elif event["fault"] == "http-5xx":
                errors = max(0.1, 0.8 + rng.normal(0, 0.25)) * (0.35 if recovering else 1.0)
                latency += severity * 0.045
            elif event["fault"] == "memory-pressure":
                memory += (105_000_000 + severity * 95_000_000) * (0.45 if recovering else 1.0)
                cpu += severity * 0.045
                latency += severity * 0.025
            elif event["fault"] == "pod-crash":
                restarts = 1.0 if offset < max(2, round(5 * 60 / interval)) else 0.0
                errors = max(0.2, 1.1 + rng.normal(0, 0.2)) * (0.4 if recovering else 1.0)
                requests = max(0.1, requests * 0.35)
                latency += severity * 0.035
            elif event["fault"] == "traffic-spike":
                requests += severity * 6.0
                cpu += severity * 0.075
                latency += severity * 0.08
                errors = max(0.0, severity * 0.25 + rng.normal(0, 0.04))
                if recovering:
                    requests = 2.5 + rng.normal(0, 0.1)
                    cpu = 0.008 + rng.normal(0, 0.001)
                    latency = 0.006 + rng.normal(0, 0.001)
                    errors = 0.0

        samples.append({
            "timestamp": timestamp.isoformat(),
            "experiment_id": experiment_id,
            "fault_label": label,
            "data_origin": "synthetic_simulation",
            "is_synthetic": "true",
            "cpu_cores": round(max(0.001, cpu), 6),
            "memory_bytes": round(max(1, memory)),
            "pod_restarts": restarts,
            "http_requests_per_second": round(max(0, requests), 4),
            "http_5xx_per_second": round(max(0, errors), 4),
            "request_latency_p95_seconds": round(max(0.001, latency), 6),
        })

    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(samples)

    ground_truth_path = destination.with_name("demodata-ground-truth.jsonl")
    truth = []
    for event in events:
        truth.append({
            "experiment_id": event["experiment_id"],
            "fault_label": event["fault"],
            "start_time": timestamps[event["start_index"]].isoformat(),
            "end_time": timestamps[event["fault_end_index"] - 1].isoformat(),
            "recovery_end_time": timestamps[event["recovery_end_index"] - 1].isoformat(),
            "status": "simulated",
            "data_origin": "synthetic_simulation",
        })
    ground_truth_path.write_text("".join(json.dumps(item, sort_keys=True) + "\n" for item in truth), encoding="utf-8")

    labels = Counter(row["fault_label"] for row in samples)
    manifest = {
        "dataset_name": "demodata",
        "synthetic": True,
        "data_origin": "synthetic_simulation",
        "created_at_utc": end.isoformat(),
        "simulated_start_utc": start.isoformat(),
        "simulated_end_utc": end.isoformat(),
        "simulated_duration_days": days,
        "rows": rows,
        "nominal_interval_seconds": interval,
        "random_seed": seed,
        "fault_runs": len(events),
        "fault_runs_per_type": {fault: sum(event["fault"] == fault for event in events) for fault in FAULTS},
        "label_row_counts": dict(labels),
        "telemetry_file": destination.name,
        "ground_truth_file": ground_truth_path.name,
        "warning": "All values and timestamps are simulated. This dataset is for UI and pipeline demonstrations only; it is not measured Kubernetes or Chaos Mesh telemetry and must not be presented as real collection or model validation.",
    }
    manifest_path = destination.with_name("demodata-manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="datasets/synthetic-demo/demodata.csv")
    parser.add_argument("--rows", type=int, default=9418)
    parser.add_argument("--days", type=float, default=7.0)
    parser.add_argument("--seed", type=int, default=42)
    arguments = parser.parse_args()
    print(json.dumps(generate(arguments.output, arguments.rows, arguments.days, arguments.seed), indent=2))
