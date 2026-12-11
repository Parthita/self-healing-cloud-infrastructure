"""Backend for the web dashboard: live overview, demo controls and the policy gate."""
from __future__ import annotations

import hmac
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
from fastapi import APIRouter, Depends, HTTPException, Security
from fastapi.responses import FileResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from . import org_policy, release, scenarios
from .audit import record
from .collector import QUERIES, query_prometheus
from .config import (
    AUDIT_PATH,
    DECIDER_ENABLED,
    DECIDER_MODEL,
    DRY_RUN,
    LLM_ENABLED,
    LLM_MODEL,
    MONITOR_MODE,
    POLICY_ADMIN_TOKEN,
    PROMETHEUS_URL,
)

WEB = Path(__file__).parent / "web"
ANCHORS = {"release_deployed", "fault_injected", "demo_reset"}
TRAFFIC = {
    # Counted by the shop front, so requests also fail when no backend pod exists.
    "ok": 'sum(rate(store_requests_total{status="ok"}[30s]))',
    "failed": 'sum(rate(store_requests_total{status="failed"}[30s]))',
}
REPLICAS = 'sum(kube_deployment_status_replicas_available{namespace="default",deployment="demo-app"})'

# The browser must ask again each time, or it keeps showing a superseded console.
FRESH = {"Cache-Control": "no-cache"}

router = APIRouter()
DASHBOARD_HEADER = APIKeyHeader(name="X-Selfheal", auto_error=False)
ADMIN_HEADER = APIKeyHeader(name="X-Admin-Token", auto_error=False)


def from_dashboard(x_selfheal: str | None = Security(DASHBOARD_HEADER)) -> None:
    """A custom header cannot be sent cross-site without permission this server never gives."""
    if x_selfheal is None:
        raise HTTPException(status_code=403, detail="Missing X-Selfheal header")


def admin(x_admin_token: str | None = Security(ADMIN_HEADER)) -> None:
    if not POLICY_ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="No administrator token is configured on the server")
    if not x_admin_token or not hmac.compare_digest(x_admin_token.encode(), POLICY_ADMIN_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Invalid administrator token")


def read_events() -> list[dict]:
    path = Path(AUDIT_PATH)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def story(events: list[dict]) -> dict | None:
    """The incident since the latest release or injected failure, one entry per stage."""
    starts = [i for i, event in enumerate(events) if event["event_type"] in ANCHORS]
    if not starts or events[starts[-1]]["event_type"] == "demo_reset":
        return None
    events = events[starts[-1]:]
    # Follow the incident that led to an action; until then, the newest one.
    acted = next((e["details"]["incident_id"] for e in events if e["event_type"] == "execution"), None)
    detected = [e for e in events if e["event_type"] == "incident_detected"]
    incident = acted or (detected[-1]["details"]["incident_id"] if detected else None)
    stages = {e["event_type"]: e for e in events if incident and e["details"].get("incident_id") == incident}
    for event in stages.values():
        event["details"].pop("logs", None)
    approval = stages.get("human_approval")
    if approval:
        # The gate's final answer is the one given after the person approved.
        stages["policy_decision"] = {**approval, "details": approval["details"]["decision"]}
    warning = next(
        (e for e in events if e["event_type"] == "diagnosis" and e["details"]["action"] == "none"
         and e["details"].get("incident_id") != incident),
        None,
    )
    return {"trigger": events[0], "stages": stages, "early_warning": warning}


def model_warning(events: list[dict], now: datetime | None = None) -> dict | None:
    """The monitor's latest model assessment, if it is current and abnormal."""
    latest = next((e for e in reversed(events) if e["event_type"] == "telemetry_observed"), None)
    if latest is None or not latest["details"].get("model", {}).get("abnormal"):
        return None
    age = ((now or datetime.now(UTC)) - datetime.fromisoformat(latest["timestamp"])).total_seconds()
    return latest["details"]["model"] if age <= 30 else None


def risk_estimate(events: list[dict], now: datetime | None = None) -> dict | None:
    """The latest failure estimate worth showing, while it is still about the near future.

    Every answer is in the audit trail; low ones are not put in front of the operator.
    """
    for event in reversed(events):
        acted = event["event_type"] == "execution" and not event["details"].get("dry_run")
        if acted or event["event_type"] == "demo_reset":
            return None  # The situation it described has been changed.
        if event["event_type"] == "risk_estimate":
            age = ((now or datetime.now(UTC)) - datetime.fromisoformat(event["timestamp"])).total_seconds()
            details = event["details"]
            return details if age <= 90 and details["status"] == "estimated" and details["probability"] >= 0.3 else None
    return None


def _history(seconds: int = 600) -> list[list[float]]:
    now = time.time()
    series = {}
    for name, query in TRAFFIC.items():
        response = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={"query": query, "start": now - seconds, "end": now, "step": 5},
            timeout=5,
        )
        response.raise_for_status()
        result = response.json()["data"]["result"]
        series[name] = {int(t): float(v) for t, v in result[0]["values"]} if result else {}
    stamps = sorted(set(series["ok"]) | set(series["failed"]))
    return [[t, series["ok"].get(t, 0.0), series["failed"].get(t, 0.0)] for t in stamps]


def _service_state(history: list, replicas: float | None) -> str:
    if replicas == 0:
        return "down"
    if not history:
        return "unknown"
    _, ok, failed = history[-1]
    return "failing" if failed > 0.1 or ok < 0.1 else "up"


@router.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(WEB / "index.html", headers=FRESH)


@router.get("/ui/{name}", include_in_schema=False)
def asset(name: str):
    if name not in {"app.js", "styles.css"}:
        raise HTTPException(status_code=404)
    return FileResponse(WEB / name, headers=FRESH)


@router.get("/api/overview", tags=["Console"])
def overview():
    from .loop import get_pending

    problem = None
    history, replicas, metrics, image = [], None, {}, None
    try:
        history = _history()
        replicas = query_prometheus(REPLICAS)
        metrics = {name: query_prometheus(query) for name, query in QUERIES.items()}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        problem = "Monitoring data is unavailable: Prometheus cannot be reached."
    try:
        image = release.current_image()
    except Exception:  # noqa: BLE001 — the page must still load when the cluster is away.
        problem = problem or "The Kubernetes cluster cannot be reached."
    events = read_events()
    return {
        "service": _service_state(history, replicas),
        "replicas": replicas,
        "image": image,
        "metrics": metrics,
        "history": history,
        "story": story(events),
        "model_warning": model_warning(events),
        "risk": risk_estimate(events),
        "pending": get_pending(),
        "settling": release.settling(),
        "dry_run": DRY_RUN,
        "mode": MONITOR_MODE,
        "analysis_model": LLM_MODEL if LLM_ENABLED else None,
        "decision_model": DECIDER_MODEL if DECIDER_ENABLED else None,
        "problem": problem,
    }


@router.get("/api/history", tags=["Console"])
def audit_history(limit: int = 100):
    rows = [e for e in read_events() if e["event_type"] != "telemetry_observed"]
    for row in rows:
        row["details"].pop("logs", None)
    return {"events": rows[-max(1, min(limit, 500)):][::-1]}


class Release(BaseModel):
    filename: str = Field(max_length=120)
    code: str = Field(max_length=release.MAX_CODE_BYTES)


@router.post("/api/release", dependencies=[Depends(from_dashboard), Depends(admin)], tags=["Demo Controls"])
def deploy(body: Release):
    try:
        return release.deploy_code(body.code, body.filename)
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"Syntax error on line {exc.lineno}: {exc.msg}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/api/scenarios/{name}", dependencies=[Depends(from_dashboard), Depends(admin)], tags=["Demo Controls"])
def break_service(name: str):
    if name not in scenarios.SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown fault scenario")
    try:
        scenarios.inject(name)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"injected": name}


@router.post("/api/reset", dependencies=[Depends(from_dashboard), Depends(admin)], tags=["Demo Controls"])
def reset_demo():
    try:
        release.reset()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"reset": True}


@router.get("/api/policy", tags=["Policy"])
def read_policy():
    try:
        policy, error = org_policy.load(), None
    except ValueError:
        policy, error = org_policy.OrgPolicy(), "The saved policy could not be read. All actions require approval until the policy is saved again."
    return {"policy": policy.model_dump(), "editable": bool(POLICY_ADMIN_TOKEN), "error": error}


class PolicyChange(BaseModel):
    policy: org_policy.OrgPolicy
    changed_by: str = Field(min_length=1, max_length=80)


@router.put("/api/policy", dependencies=[Depends(admin)], tags=["Policy"])
def write_policy(change: PolicyChange):
    try:
        before = org_policy.load().model_dump()
    except ValueError:
        before = None
    org_policy.save(change.policy)
    record("policy_changed", {"changed_by": change.changed_by, "before": before, "after": change.policy.model_dump()}, AUDIT_PATH)
    return {"policy": change.policy.model_dump()}
