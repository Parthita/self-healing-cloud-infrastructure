"""Run one bounded fault trial and label observed telemetry from its ground truth."""
from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from pathlib import Path

import pandas as pd

from .collector import collect
from .config import GROUND_TRUTH_PATH
from .faults import run as inject_fault
from .health import HEALTH_COLUMNS, is_healthy, recovered_at


def apply_ground_truth_labels(
    telemetry_path: str, ground_truth_path: str, output_path: str, experiment_id: str
) -> dict:
    """Label samples from the recorded fault start until its effect has cleared.

    A fault such as a memory leak outlasts the injector, and Prometheus shows it
    late. If telemetry turns unhealthy after the fault starts, the label runs until
    the first healthy streak after both that point and the injector's end, or to the
    end of the trial. Otherwise only the injection interval is labeled.
    """
    telemetry_file = Path(telemetry_path)
    truth_file = Path(ground_truth_path)
    frame = pd.read_csv(telemetry_file)
    required = {"timestamp", "experiment_id"}
    if not required.issubset(frame.columns):
        raise ValueError(f"Telemetry must contain columns: {sorted(required)}")
    if experiment_id not in set(frame["experiment_id"].astype(str)):
        raise ValueError(f"No telemetry samples found for experiment {experiment_id}")
    if not truth_file.is_file():
        raise FileNotFoundError(f"Ground-truth file not found: {truth_file}")

    events = [
        json.loads(line)
        for line in truth_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    selected = [event for event in events if str(event.get("experiment_id")) == experiment_id]
    starts = [event for event in selected if event.get("start_time") and event.get("fault_label")]
    ends = [event for event in selected if event.get("end_time")]
    if len(starts) != 1 or len(ends) != 1:
        raise ValueError(f"Expected one start and one end ground-truth record for {experiment_id}")
    if ends[0].get("status") != "completed":
        raise ValueError(f"Fault injection did not complete successfully for {experiment_id}")

    start = pd.to_datetime(starts[0]["start_time"], utc=True)
    end = pd.to_datetime(ends[0]["end_time"], utc=True)
    if end < start:
        raise ValueError(f"Ground-truth end precedes start for {experiment_id}")

    timestamps = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Telemetry contains invalid timestamps")
    matching_run = frame["experiment_id"].astype(str).eq(experiment_id)
    active_fault = matching_run & timestamps.between(start, end, inclusive="both")
    if HEALTH_COLUMNS.issubset(frame.columns):
        run = frame.loc[matching_run].assign(_at=timestamps[matching_run]).sort_values("_at")
        samples = [(row["_at"], is_healthy(row)) for row in run.to_dict("records")]
        impacted = next((at for at, healthy in samples if at >= start and not healthy), None)
        if impacted is not None:
            recovered = recovered_at(samples, max(impacted, end))
            active_fault = matching_run & (timestamps >= start)
            if recovered is not None:
                active_fault &= timestamps < recovered
    if "fault_label" not in frame.columns:
        frame["fault_label"] = "normal"
    frame.loc[matching_run, "fault_label"] = "normal"
    frame.loc[active_fault, "fault_label"] = str(starts[0]["fault_label"])

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(destination, index=False)
    return {
        "experiment_id": experiment_id,
        "samples": len(frame),
        "fault_samples": int(active_fault.sum()),
        "fault_label": str(starts[0]["fault_label"]),
        "fault_start": start.isoformat(),
        "fault_end": end.isoformat(),
        "output": str(destination),
    }


def run_experiment(
    fault: str,
    duration: int,
    baseline_seconds: int,
    recovery_seconds: int,
    interval_seconds: int,
    output_path: str,
    ground_truth_path: str = GROUND_TRUTH_PATH,
) -> dict:
    if min(duration, baseline_seconds, recovery_seconds, interval_seconds) < 1:
        raise ValueError("All trial durations and the sampling interval must be positive")
    experiment_id = str(uuid.uuid4())
    total_seconds = baseline_seconds + duration + recovery_seconds
    collector_errors: list[Exception] = []

    def collect_trial() -> None:
        try:
            collect(total_seconds, interval_seconds, "unlabeled", experiment_id, output_path)
        except Exception as exc:  # noqa: BLE001 — thread exceptions must be re-raised in the caller.
            collector_errors.append(exc)

    collector_thread = threading.Thread(target=collect_trial, name=f"collector-{experiment_id}")
    collector_thread.start()
    time.sleep(baseline_seconds)
    try:
        inject_fault(fault, duration, experiment_id, ground_truth_path)
        time.sleep(recovery_seconds)
    finally:
        collector_thread.join()
    if collector_errors:
        raise RuntimeError("Telemetry collection failed") from collector_errors[0]
    return apply_ground_truth_labels(output_path, ground_truth_path, output_path, experiment_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fault",
        choices=["normal", "pod-crash", "memory-pressure", "memory-leak", "http-5xx", "traffic-spike"],
        required=True,
    )
    parser.add_argument("--duration", type=int, default=45)
    parser.add_argument("--baseline-seconds", type=int, default=120)
    parser.add_argument("--recovery-seconds", type=int, default=180)
    parser.add_argument("--interval-seconds", type=int, default=5)
    parser.add_argument("--output", default="data/telemetry-local.csv")
    parser.add_argument("--ground-truth", default=GROUND_TRUTH_PATH)
    args = parser.parse_args()
    result = run_experiment(
        fault=args.fault,
        duration=args.duration,
        baseline_seconds=args.baseline_seconds,
        recovery_seconds=args.recovery_seconds,
        interval_seconds=args.interval_seconds,
        output_path=args.output,
        ground_truth_path=args.ground_truth,
    )
    print(json.dumps(result, indent=2))
