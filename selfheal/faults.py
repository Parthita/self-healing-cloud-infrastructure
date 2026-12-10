import argparse
import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import GROUND_TRUTH_PATH

def kubectl(*args):
    return subprocess.run(["kubectl", *args], check=True, text=True, capture_output=True)

def log_experiment(fault: str, duration: int, experiment_id: str):
    path = Path(GROUND_TRUTH_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "experiment_id": experiment_id,
        "fault_label": fault,
        "start_time": datetime.now(timezone.utc).isoformat(),
        "planned_duration_seconds": duration,
        "status": "running",
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

def run(fault: str, duration: int):
    experiment_id = str(uuid.uuid4())
    log_experiment(fault, duration, experiment_id)
    print(f"experiment_id={experiment_id} fault={fault}")
    try:
        if fault == "pod-crash":
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                pods = kubectl("get", "pods", "-l", "app=demo-app", "-o", "jsonpath={.items[0].metadata.name}").stdout.strip()
                if pods:
                    kubectl("delete", "pod", pods, "--wait=false")
                time.sleep(5)
        elif fault in {"memory-pressure", "memory-leak"}:
            import requests
            deadline = time.monotonic() + duration
            endpoint = "/debug/leak" if fault == "memory-leak" else "/debug/allocate"
            while time.monotonic() < deadline:
                try:
                    params = {"mb": 24, "seconds": 5} if fault == "memory-pressure" else {"mb": 24}
                    requests.get(f"http://127.0.0.1:8000{endpoint}", params=params, timeout=10).raise_for_status()
                except requests.HTTPError:
                    break
                time.sleep(2)
        elif fault == "http-5xx":
            import requests
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                try:
                    requests.get("http://127.0.0.1:8000/debug/fail", timeout=3)
                except requests.RequestException:
                    pass
                time.sleep(0.2)
        else:
            raise ValueError(f"Unsupported fault: {fault}")
    finally:
        with Path(GROUND_TRUTH_PATH).open("a", encoding="utf-8") as f:
            f.write(json.dumps({"experiment_id": experiment_id, "end_time": datetime.now(timezone.utc).isoformat(), "status": "completed"}) + "\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fault", choices=["pod-crash", "memory-pressure", "memory-leak", "http-5xx"])
    parser.add_argument("--duration", type=int, default=60)
    args = parser.parse_args()
    run(args.fault, args.duration)
