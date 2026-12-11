"""Reset the local workload, confirm a healthy baseline, and run one labeled trial."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import requests

from selfheal.collector import QUERIES, query_prometheus
from selfheal.config import GROUND_TRUTH_PATH, KUBE_CONTEXT
from selfheal.experiment import run_experiment
from selfheal.health import is_healthy
from selfheal.release import QUIET_SECONDS, reset


def _kubectl() -> str:
    return shutil.which("kubectl") or str(Path(".tools/bin/kubectl"))


def _wait_for_app() -> subprocess.Popen:
    command = [_kubectl(), "--context", KUBE_CONTEXT, "port-forward", "svc/demo-app", "8000:8000"]
    forward = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            if requests.get("http://127.0.0.1:8000/health", timeout=2).status_code == 200:
                return forward
        except requests.RequestException:
            pass
        # Another port-forward may already own 8000. Accept it only if health responds.
        if forward.poll() is not None:
            try:
                if requests.get("http://127.0.0.1:8000/health", timeout=2).status_code == 200:
                    return forward
            except requests.RequestException:
                break
        time.sleep(1)
    forward.terminate()
    raise RuntimeError("The demo app did not become reachable through its port-forward")


def _record_pretrial(experiment_id: str, reset_at: str, metrics: dict) -> None:
    path = Path(GROUND_TRUTH_PATH)
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for event in events:
        if str(event.get("experiment_id")) == experiment_id and event.get("start_time"):
            event["pretrial_reset_at_utc"] = reset_at
            event["pretrial_metrics"] = metrics
            event["pretrial_settle_seconds"] = QUIET_SECONDS + 5
            break
    path.write_text("".join(json.dumps(event, sort_keys=True) + "\n" for event in events), encoding="utf-8")


def run_reset_trial(fault: str, output: str, baseline_seconds: int, duration: int, recovery_seconds: int, interval_seconds: int) -> dict:
    reset()
    reset_at = datetime.now(UTC).isoformat()
    subprocess.run(
        [_kubectl(), "--context", KUBE_CONTEXT, "rollout", "status", "deployment/demo-app", "--timeout=120s"],
        check=True,
        capture_output=True,
        text=True,
        timeout=125,
    )
    subprocess.run(
        [_kubectl(), "--context", KUBE_CONTEXT, "rollout", "status", "deployment/loadgen", "--timeout=120s"],
        check=True,
        capture_output=True,
        text=True,
        timeout=125,
    )
    time.sleep(QUIET_SECONDS + 5)
    forward = _wait_for_app()
    try:
        metrics = {name: query_prometheus(query) for name, query in QUERIES.items()}
        if not is_healthy(metrics):
            raise RuntimeError(f"Reset baseline is not healthy; refusing to inject fault: {metrics}")
        result = run_experiment(
            fault=fault,
            duration=duration,
            baseline_seconds=baseline_seconds,
            recovery_seconds=recovery_seconds,
            interval_seconds=interval_seconds,
            output_path=output,
        )
        _record_pretrial(result["experiment_id"], reset_at, metrics)
        return {**result, "pretrial_reset_at_utc": reset_at, "pretrial_metrics": metrics}
    finally:
        forward.terminate()
        try:
            forward.wait(timeout=5)
        except subprocess.TimeoutExpired:
            forward.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=["memory-leak", "http-5xx", "memory-pressure", "pod-crash", "traffic-spike", "normal"], required=True)
    parser.add_argument("--output", default="data/telemetry-reset-trials.csv")
    parser.add_argument("--baseline-seconds", type=int, default=10)
    parser.add_argument("--duration", type=int, default=12)
    parser.add_argument("--recovery-seconds", type=int, default=30)
    parser.add_argument("--interval-seconds", type=int, default=5)
    args = parser.parse_args()
    result = run_reset_trial(args.fault, args.output, args.baseline_seconds, args.duration, args.recovery_seconds, args.interval_seconds)
    print(json.dumps(result, indent=2))
