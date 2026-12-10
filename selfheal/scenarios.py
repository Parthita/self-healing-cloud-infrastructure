"""One-click failures for the demo. Each acts only on the local demo workload."""
from __future__ import annotations

import argparse
import subprocess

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
    "stuck-pool": "Stuck database connections",
    "traffic-spike": "Traffic spike",
    "pods-down": "All pods down",
}


def _in_loadgen(code: str) -> list[str]:
    return ["kubectl", "--context", KUBE_CONTEXT, "-n", NAMESPACE, "exec", "deploy/loadgen", "--", "python", "-c", code]


def inject(name: str) -> None:
    if name not in SCENARIOS or NAMESPACE != "default":
        raise ValueError(f"Unknown scenario or namespace: {name}")
    QUIET_PATH.unlink(missing_ok=True)
    record("fault_injected", {"scenario": name, "title": SCENARIOS[name]}, AUDIT_PATH)
    if name == "pods-down":
        from .executor import apps_api
        apps_api().patch_namespaced_deployment_scale("demo-app", NAMESPACE, {"spec": {"replicas": 0}})
    elif name == "traffic-spike":
        # Keeps sending for five minutes, or until the demo is reset.
        subprocess.Popen(_in_loadgen(SPIKE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.run(_in_loadgen(LEAK if name == "memory-leak" else POOL), check=True, capture_output=True, timeout=90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    inject(parser.parse_args().scenario)
