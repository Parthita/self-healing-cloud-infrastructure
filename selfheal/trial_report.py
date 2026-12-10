"""Compare monitor modes across labeled trials: detection, recovery and false alerts.

Detection times come from the monitor's audit log. Recovery is judged from the
experiment collector's telemetry with one rule for every mode, so the self-healing
verifier does not grade its own work.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

import pandas as pd

from .config import AUDIT_PATH, GROUND_TRUTH_PATH
from .health import HEALTHY_STREAK, is_healthy, recovered_at


def _read_jsonl(path: str) -> list[dict]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _time(value: str) -> pd.Timestamp:
    return pd.to_datetime(value, utc=True)


def analyze_trial(trial: pd.DataFrame, truth: list[dict], audit: list[dict]) -> dict:
    trial = trial.assign(_at=pd.to_datetime(trial["timestamp"], utc=True)).sort_values("_at")
    experiment_id = str(trial["experiment_id"].iloc[0])
    result: dict = {"experiment_id": experiment_id}
    records = [row for row in truth if str(row.get("experiment_id")) == experiment_id]
    start = next((row for row in records if row.get("start_time")), None)
    end = next((row for row in records if row.get("end_time")), None)
    if not start or not end or end.get("status") != "completed":
        return {**result, "excluded": "fault injection has no completed ground-truth record"}

    fault_start = _time(start["start_time"])
    first, last = trial["_at"].iloc[0], trial["_at"].iloc[-1]
    result["fault"] = start["fault_label"]

    in_window = [
        event for event in audit
        if event["event_type"] in {"telemetry_observed", "incident_detected"}
        and first <= _time(event["details"].get("observed_at", event["timestamp"])) <= last
    ]
    cycles = [event for event in in_window if event["event_type"] == "telemetry_observed"]
    arms = set()
    for event in cycles:
        mode = event["details"].get("mode", "unknown")
        dry_run = mode == "selfheal" and event["details"].get("dry_run")
        arms.add("selfheal_dry_run" if dry_run else mode)
    if len(arms) != 1 or "unknown" in arms:
        return {**result, "excluded": f"expected one known monitor mode during the trial, found {sorted(arms)}"}
    result["mode"] = arms.pop()

    samples = [(row["_at"], is_healthy(row)) for row in trial.to_dict("records")]
    if any(not healthy for at, healthy in samples if at < fault_start):
        return {**result, "excluded": "service was already unhealthy before the fault"}

    incidents = sorted(
        _time(event["details"]["observed_at"])
        for event in in_window if event["event_type"] == "incident_detected"
    )
    result["pre_fault_cycles"] = sum(_time(event["timestamp"]) < fault_start for event in cycles)
    result["pre_fault_alerts"] = sum(at < fault_start for at in incidents)
    detected = next((at for at in incidents if at >= fault_start), None)
    result["detected"] = detected is not None
    result["time_to_detect_seconds"] = (detected - fault_start).total_seconds() if detected is not None else None

    impacted = next((at for at, healthy in samples if at >= fault_start and not healthy), None)
    result["impact_observed"] = impacted is not None
    recovered = None
    if impacted is not None and detected is not None:
        recovered = recovered_at(samples, max(detected, impacted))
    result["recovered"] = recovered is not None if impacted is not None else None
    result["time_to_recover_seconds"] = (recovered - detected).total_seconds() if recovered is not None else None
    return result


def summarize(trials: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for trial in trials:
        if "excluded" not in trial:
            groups.setdefault((trial["fault"], trial["mode"]), []).append(trial)
    summary = []
    for (fault, mode), rows in sorted(groups.items()):
        detect = [row["time_to_detect_seconds"] for row in rows if row["detected"]]
        recover = [row["time_to_recover_seconds"] for row in rows if row["recovered"]]
        impacted = sum(row["impact_observed"] for row in rows)
        cycles = sum(row["pre_fault_cycles"] for row in rows)
        summary.append({
            "fault": fault,
            "mode": mode,
            "trials": len(rows),
            "detected": len(detect),
            "mean_time_to_detect_seconds": mean(detect) if detect else None,
            "trials_with_impact": impacted,
            "recovered": len(recover),
            "recovery_success_rate": len(recover) / impacted if impacted else None,
            # Averages recovered trials only; read it with the success rate.
            "mean_time_to_recover_seconds": mean(recover) if recover else None,
            "false_positive_rate": sum(row["pre_fault_alerts"] for row in rows) / cycles if cycles else None,
        })
    return summary


def report(telemetry_path: str, ground_truth_path: str = GROUND_TRUTH_PATH, audit_path: str = AUDIT_PATH) -> dict:
    telemetry = pd.read_csv(telemetry_path)
    truth, audit = _read_jsonl(ground_truth_path), _read_jsonl(audit_path)
    trials = [
        analyze_trial(trial, truth, audit)
        for _, trial in telemetry.groupby("experiment_id", sort=False)
    ]
    return {"healthy_streak_samples": HEALTHY_STREAK, "summary": summarize(trials), "trials": trials}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/telemetry-local.csv")
    parser.add_argument("--ground-truth", default=GROUND_TRUTH_PATH)
    parser.add_argument("--audit", default=AUDIT_PATH)
    parser.add_argument("--output", default="reports/trial-comparison.json")
    args = parser.parse_args()
    result = report(args.input, args.ground_truth, args.audit)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
