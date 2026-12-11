"""Build a shareable dataset from completed local Prometheus fault trials."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path


def package(inputs: list[str], ground_truth: str, output: str) -> dict:
    truth_rows = [
        json.loads(line)
        for line in Path(ground_truth).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    starts = {
        str(row["experiment_id"]): row
        for row in truth_rows
        if row.get("fault_label") and row.get("start_time")
    }
    ends = {
        str(row["experiment_id"]): row
        for row in truth_rows
        if row.get("end_time")
    }
    completed = {
        run_id
        for run_id in starts
        if run_id in ends and ends[run_id].get("status") == "completed"
    }

    rows: list[dict[str, str]] = []
    fields: list[str] | None = None
    for input_path in inputs:
        with Path(input_path).open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not {"timestamp", "experiment_id", "fault_label"}.issubset(reader.fieldnames):
                raise ValueError(f"Telemetry CSV has an unexpected schema: {input_path}")
            if fields is None:
                fields = list(reader.fieldnames)
            elif fields != list(reader.fieldnames):
                raise ValueError("Input telemetry CSV files must have identical columns")
            rows.extend(row for row in reader if row["experiment_id"] in completed)
    if not fields or not rows:
        raise ValueError("No telemetry rows match completed ground-truth experiments")
    rows.sort(key=lambda row: (row["timestamp"], row["experiment_id"]))

    run_rows: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        run_rows.setdefault(row["experiment_id"], []).append(row)
    selected_truth = []
    trials = []
    for run_id, samples in run_rows.items():
        start, end = starts[run_id], ends[run_id]
        labels = dict(Counter(row["fault_label"] for row in samples))
        selected_truth.extend((start, end))
        trial = {
            "experiment_id": run_id,
            "fault": start["fault_label"],
            "status": "completed",
            "samples": len(samples),
            "label_counts": labels,
            "fault_start": start["start_time"],
            "fault_end": end["end_time"],
        }
        for key in ("pretrial_reset_at_utc", "pretrial_metrics"):
            if key in start:
                trial[key] = start[key]
        trials.append(trial)

    destination = Path(output)
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "telemetry.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (destination / "ground_truth.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in selected_truth),
        encoding="utf-8",
    )

    manifest = {
        "created_at_utc": datetime.now(UTC).isoformat(),
        "source": "live Prometheus scrapes from the local kind cluster; measured, not simulated",
        "sampling_target_seconds": 5,
        "telemetry_rows": len(rows),
        "completed_trials": len(trials),
        "fault_sample_counts": dict(Counter(row["fault_label"] for row in rows)),
        "trials": trials,
        "excluded_experiment_ids": sorted(set(starts) - completed),
        "notes": [
            "Only completed runs are included; failed or incomplete collection attempts are excluded.",
            "One run is one experimental group. These data do not establish production performance.",
            "Fault-impact labels can continue after injection ends until the collector observes recovery.",
            f"{sum('pretrial_reset_at_utc' in trial for trial in trials)} of {len(trials)} runs record a Kubernetes workload reset, settled baseline, and measured pretrial metrics; earlier runs may carry residual state. Group holdout prevents same-run leakage but not cross-run carryover.",
        ],
    }
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"telemetry_rows": len(rows), "completed_trials": len(trials), "fault_sample_counts": manifest["fault_sample_counts"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        nargs="+",
        default=["data/telemetry-fast.csv", "data/telemetry-repeats.csv", "data/telemetry-clean-control.csv"],
    )
    parser.add_argument("--ground-truth", default="data/ground_truth.jsonl")
    parser.add_argument("--output", default="datasets/local-kubernetes/dec11-live-trials")
    args = parser.parse_args()
    print(json.dumps(package(args.input, args.ground_truth, args.output), indent=2))
