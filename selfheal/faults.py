import argparse
import json
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from .config import GROUND_TRUTH_PATH


def kubectl(*args):
    return subprocess.run(["kubectl", *args], check=True, text=True, capture_output=True)

def log_experiment(fault: str, duration: int, experiment_id: str, ground_truth_path: str):
    path = Path(ground_truth_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "experiment_id": experiment_id,
        "fault_label": fault,
        "start_time": datetime.now(UTC).isoformat(),
        "planned_duration_seconds": duration,
        "status": "running",
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

def run(
    fault: str,
    duration: int,
    experiment_id: str | None = None,
    ground_truth_path: str = GROUND_TRUTH_PATH,
):
    experiment_id = experiment_id or str(uuid.uuid4())
    log_experiment(fault, duration, experiment_id, ground_truth_path)
    print(f"experiment_id={experiment_id} fault={fault}")
    status = "completed"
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
        elif fault == "normal":
            # A labeled no-injection control run for the local workload baseline.
            time.sleep(duration)
        elif fault == "traffic-spike":
            import requests

            deadline = time.monotonic() + duration

            def worker() -> None:
                while time.monotonic() < deadline:
                    try:
                        requests.get(
                            "http://127.0.0.1:8000/work",
                            params={"iterations": 900_000},
                            timeout=2,
                        )
                    except requests.RequestException:
                        pass

            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(worker) for _ in range(4)]
                for future in futures:
                    future.result()
        else:
            raise ValueError(f"Unsupported fault: {fault}")
    except Exception:
        status = "failed"
        raise
    finally:
        with Path(ground_truth_path).open("a", encoding="utf-8") as f:
            f.write(json.dumps({"experiment_id": experiment_id, "end_time": datetime.now(UTC).isoformat(), "status": status}) + "\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "fault",
        choices=["normal", "pod-crash", "memory-pressure", "memory-leak", "http-5xx", "traffic-spike"],
    )
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--experiment-id")
    parser.add_argument("--ground-truth", default=GROUND_TRUTH_PATH)
    args = parser.parse_args()
    run(args.fault, args.duration, args.experiment_id, args.ground_truth)
