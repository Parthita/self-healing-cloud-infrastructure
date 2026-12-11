"""Build an uploaded demo-app release, deploy it, and remember the last good image."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .audit import record
from .collector import QUERIES, query_prometheus
from .config import AUDIT_PATH, NAMESPACE
from .coordination import control_lock
from .health import is_healthy

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = Path("data/release_state.json")
BASE_IMAGE = "selfheal-demo:0.1"
CLUSTER = "selfheal"
RECENT_SECONDS = 900
QUIET_PATH = Path("data/quiet_until")
GENERATION_PATH = Path("data/generation")
QUIET_SECONDS = 75  # Readings from before a reset linger for about a minute.
MAX_CODE_BYTES = 200_000


def settling() -> bool:
    """True just after a reset, while old readings could still trigger an action."""
    return QUIET_PATH.exists() and time.time() < float(QUIET_PATH.read_text())


def generation() -> str:
    """Changes with every release and reset, so older analysis can be discarded."""
    return GENERATION_PATH.read_text() if GENERATION_PATH.exists() else ""


def _new_generation() -> None:
    GENERATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    GENERATION_PATH.write_text(uuid.uuid4().hex)


def read_state() -> dict:
    return json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}


def _write_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def recent_release() -> dict | None:
    """The release now running, if it is new and has a known good image to return to."""
    state = read_state()
    image, good = state.get("current_image"), state.get("known_good_image")
    if not image or not good or image == good:
        return None
    age = (datetime.now(UTC) - datetime.fromisoformat(state["deployed_at"])).total_seconds()
    if age > RECENT_SECONDS:
        return None
    return {"image": image, "previous_image": good, "seconds_ago": round(age)}


def current_image() -> str:
    from .executor import apps_api

    deployment = apps_api().read_namespaced_deployment("demo-app", NAMESPACE)
    return next(c.image for c in deployment.spec.template.spec.containers if c.name == "app")


def set_image(image: str) -> None:
    """Point the allowlisted deployment at a locally built demo image."""
    if not image.startswith("selfheal-demo:") or NAMESPACE != "default":
        raise ValueError("Image or namespace is outside the demo allowlist")
    from .executor import apps_api

    body = {"spec": {"template": {"spec": {"containers": [{"name": "app", "image": image}]}}}}
    apps_api().patch_namespaced_deployment("demo-app", NAMESPACE, body)


def mark_rolled_back(image: str) -> None:
    _write_state({**read_state(), "current_image": image})


def _run(*command: str) -> None:
    done = subprocess.run(command, check=False, capture_output=True, text=True, errors="replace", timeout=300)
    if done.returncode:
        raise RuntimeError(f"{Path(command[0]).stem} failed: {done.stderr.strip()[-1500:]}")


def _service_is_healthy() -> bool:
    return is_healthy({name: query_prometheus(query) for name, query in QUERIES.items()})


def deploy_code(code: str, filename: str = "app.py") -> dict:
    if len(code.encode()) > MAX_CODE_BYTES:
        raise ValueError("Uploaded file is too large")
    compile(code, filename, "exec")  # Syntax check only; the code is not run on this machine.
    kind = shutil.which("kind") or str(ROOT / ".tools" / "bin" / "kind.exe")
    tag = f"selfheal-demo:rel-{datetime.now(UTC):%H%M%S}-{uuid.uuid4().hex[:4]}"
    build = ROOT / "data" / "builds" / tag.split(":")[1]
    build.mkdir(parents=True, exist_ok=True)
    (build / "app.py").write_text(code, encoding="utf-8")
    shutil.copy(ROOT / "demo-app" / "Dockerfile", build / "Dockerfile")

    _run("docker", "build", "-t", tag, str(build))
    _run(kind, "load", "docker-image", tag, "--name", CLUSTER)
    # The slow build is over; switching images must not interleave with a recovery.
    with control_lock():
        previous = current_image()
        # Only an image that is serving well may become the rollback target.
        good = previous if _service_is_healthy() else read_state().get("known_good_image")
        _new_generation()
        QUIET_PATH.unlink(missing_ok=True)
        set_image(tag)
        release = {
            "current_image": tag,
            "known_good_image": good,
            "deployed_at": datetime.now(UTC).isoformat(),
            "filename": Path(filename).name,
        }
        _write_state(release)
    record("release_deployed", release, AUDIT_PATH)
    return release


def reset() -> None:
    """Return to one pod of the original image with normal traffic and clean state."""
    from .executor import apps_api

    with control_lock():
        _new_generation()
        QUIET_PATH.parent.mkdir(parents=True, exist_ok=True)
        QUIET_PATH.write_text(str(time.time() + QUIET_SECONDS))
        set_image(BASE_IMAGE)
        api = apps_api()
        api.patch_namespaced_deployment_scale("demo-app", NAMESPACE, {"spec": {"replicas": 1}})
        # A restart clears leaked memory or stuck connections, and ends any traffic spike.
        stamp = {"spec": {"template": {"metadata": {"annotations": {"selfheal/resetAt": datetime.now(UTC).isoformat()}}}}}
        for name in ("demo-app", "loadgen"):
            api.patch_namespaced_deployment(name, NAMESPACE, stamp)
        for path in (STATE_PATH, Path("data/pending_approvals.json"), Path("data/policy_state.json")):
            path.unlink(missing_ok=True)
        record("demo_reset", {"image": BASE_IMAGE}, AUDIT_PATH)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("file", nargs="?", help="Python file to release as the demo app")
    group.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    if args.reset:
        reset()
        print(f"Reset to {BASE_IMAGE}")
    else:
        path = Path(args.file)
        print(json.dumps(deploy_code(path.read_text(encoding="utf-8"), path.name), indent=2))
