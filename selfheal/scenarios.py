"""One-click failures for the demo. Each acts only on the local demo workload."""
from __future__ import annotations

import argparse
import subprocess
import time

from .audit import record
from .config import AUDIT_PATH, KUBE_CONTEXT, NAMESPACE
from .release import QUIET_PATH

# Run inside the load generator pod, so no port-forward is needed.
LEAK = """
import time, urllib.request
for _ in range(8):
    try:
        urllib.request.urlopen("http://demo-app:8000/debug/leak?mb=24", timeout=10).read()
    except Exception:
        break
    time.sleep(1)
"""
# One step every 25 seconds, about three minutes to the threshold. Stops if the app restarts.
SLOW_LEAK = """
import json, time, urllib.request
held = 0
for _ in range(8):
    try:
        with urllib.request.urlopen("http://demo-app:8000/debug/leak?mb=24", timeout=10) as reply:
            now = json.load(reply)["retained_mb"]
    except Exception:
        break
    if now < held:
        break
    held = now
    time.sleep(25)
"""
POOL = 'import urllib.request; urllib.request.urlopen("http://demo-app:8000/debug/exhaust-pool", timeout=10).read()'
SPIKE = """
import threading, time, urllib.request
def user(end):
    while time.time() < end:
        try:
            urllib.request.urlopen("http://demo-app:8000/work?iterations=900000", timeout=10).read()
        except Exception:
            pass
        time.sleep(0.6)
users = [threading.Thread(target=user, args=(time.time() + 300,)) for _ in range(4)]
for thread in users:
    thread.start()
"""

SCENARIOS = {
    "memory-leak": "Memory leak",
    "slow-leak": "Gradual memory leak",
    "stuck-pool": "Connection pool exhaustion",
    "traffic-spike": "Traffic surge",
    "pods-down": "Service outage",
}


def _in_loadgen(code: str) -> list[str]:
    return ["kubectl", "--context", KUBE_CONTEXT, "-n", NAMESPACE, "exec", "deploy/loadgen", "--", "python", "-c", code]


def _use_one_pod() -> None:
    from .executor import apps_api, current_replicas

    if current_replicas() > 1:
        apps_api().patch_namespaced_deployment_scale("demo-app", NAMESPACE, {"spec": {"replicas": 1}})
        time.sleep(15)


def inject(name: str) -> None:
    if name not in SCENARIOS or NAMESPACE != "default":
        raise ValueError(f"Unknown scenario or namespace: {name}")
    QUIET_PATH.unlink(missing_ok=True)
    if name in {"memory-leak", "slow-leak", "stuck-pool"}:
        _use_one_pod()
    record("fault_injected", {"scenario": name, "title": SCENARIOS[name]}, AUDIT_PATH)
    if name == "pods-down":
        from .executor import apps_api
        apps_api().patch_namespaced_deployment_scale("demo-app", NAMESPACE, {"spec": {"replicas": 0}})
    elif name in {"traffic-spike", "slow-leak"}:
        # Runs on in the background; a reset ends it by restarting the load generator.
        subprocess.Popen(_in_loadgen(SPIKE if name == "traffic-spike" else SLOW_LEAK), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.run(_in_loadgen(LEAK if name == "memory-leak" else POOL), check=True, capture_output=True, timeout=90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    inject(parser.parse_args().scenario)
