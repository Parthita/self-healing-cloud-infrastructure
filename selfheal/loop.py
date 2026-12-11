"""Live observation and incident orchestration for a local Prometheus + Kubernetes demo."""
from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd

from . import notify, suggest
from .audit import record
from .collector import QUERIES, query_prometheus
from .config import (
    AUDIT_PATH,
    CPU_LIMIT_CORES,
    DECIDER_ENABLED,
    DRY_RUN,
    MEMORY_ALERT_RATIO,
    MEMORY_LIMIT_BYTES,
    MONITOR_MODE,
    MONITOR_MODES,
)
from .coordination import control_lock
from .decider import review
from .executor import current_replicas, execute, recent_logs
from .features import build_features
from .forecast import ACT_SECONDS, memory_forecast
from .org_policy import OrgPolicy
from .org_policy import load as load_org_policy
from .policy import PolicyDecision, PolicyEngine
from .rca import RecoveryProposal, diagnose
from .release import recent_release, settling
from .verify import verify_recovery

REPLICAS_QUERY = 'sum(kube_deployment_status_replicas_available{namespace="default",deployment="demo-app"})'
MEMORY_EARLIER_QUERY = QUERIES["memory_bytes"].replace('container!=""}', 'container!=""} offset 2m')
LOG_SIGNALS = re.compile(r"\b(ERROR|CRITICAL|WARNING|Traceback|OOM|[A-Za-z]+Error|[A-Za-z]+Exception)\b|exhausted|refused|timed out")
PENDING_PATH = "data/pending_approvals.json"
MEMORY_LIMIT = MEMORY_LIMIT_BYTES
POLICY = PolicyEngine()
MODEL_REUSE_SECONDS = 30
SETTLE_SECONDS = 30  # Let the action take effect before judging it.
_model_answers: dict = {}


def _reuse(kind: str, key: tuple, ask):
    """Do not call a rate-limited model every cycle while one incident persists."""
    previous = _model_answers.get((kind, key))
    if previous and time.monotonic() - previous[0] < MODEL_REUSE_SECONDS:
        return previous[1]
    answer = ask()
    _model_answers[(kind, key)] = (time.monotonic(), answer)
    return answer


def observe() -> dict:
    values = {name: query_prometheus(query) for name, query in QUERIES.items()}
    # An empty 5xx series means no errors have been observed yet, not a scrape
    # failure. CPU and memory are the minimum signals needed for this demo.
    replicas = query_prometheus(REPLICAS_QUERY)
    # With no pods running there is no usage to read; that is the failure itself.
    required = [] if replicas == 0 else ["cpu_cores", "memory_bytes"]
    if any(values.get(name) is None for name in required):
        raise RuntimeError("Prometheus is missing required demo-app telemetry; check scrape target and wait for samples")
    metrics = {k: (0.0 if v is None else float(v)) for k, v in values.items()}
    if replicas is not None:
        metrics["replicas_available"] = replicas
    return metrics


def forecast(metrics: dict) -> float | None:
    schema_path = Path("models/schema.json")
    model_path = Path("models/failure_predictor.joblib")
    history_path = Path("data/telemetry-live.csv")
    if not schema_path.exists() or not model_path.exists():
        return None
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if any(column not in metrics for column in schema.get("metric_columns", [])):
        return None
    row = {**metrics, "timestamp": datetime.now(UTC).isoformat()}
    history = pd.read_csv(history_path) if history_path.exists() else pd.DataFrame()
    history = pd.concat([history, pd.DataFrame([row])], ignore_index=True).tail(schema.get("window", 12))
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history.to_csv(history_path, index=False)
    features = build_features(history, window=schema.get("window", 12), columns=schema["metric_columns"])
    model = joblib.load(model_path)
    classes = list(model.classes_)
    return float(model.predict_proba(features.tail(1))[:, classes.index(1)][0]) if 1 in classes else 0.0


def anomaly_reasons(metrics: dict) -> list[str]:
    reasons = []
    if metrics.get("replicas_available") == 0:
        reasons.append("No application pods are available to serve requests")
    if metrics["cpu_cores"] >= CPU_LIMIT_CORES * 0.9:
        reasons.append("CPU usage at or above 90% of the container limit")
    if metrics["memory_bytes"] >= MEMORY_LIMIT * MEMORY_ALERT_RATIO:
        reasons.append(f"Memory usage at or above {MEMORY_ALERT_RATIO:.0%} of the container limit")
    if metrics["pod_restarts"] > 0:
        reasons.append("Container restarts detected in the last five minutes")
    if metrics["http_5xx_per_second"] >= 0.1:
        reasons.append("HTTP 5xx rate at or above 0.1 responses/second")
    if metrics["request_latency_p95_seconds"] is not None and metrics["request_latency_p95_seconds"] >= 1:
        reasons.append("95th percentile request latency at or above 1 second")
    return reasons


def log_signals(logs: list[str]) -> list[str]:
    """Cheap first pass over the log stream; the model only reads flagged windows."""
    hits = [line for line in logs if LOG_SIGNALS.search(line)]
    noun = "line" if len(hits) == 1 else "lines"
    return [f"{len(hits)} warning or error {noun} in the application logs"] if hits else []


def _save_pending(incident_id: str, proposal: dict, signals: dict) -> None:
    path = Path(PENDING_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = json.loads(path.read_text()) if path.exists() else {}
    # One open request per action: repeated cycles must not pile up approvals.
    pending = {key: item for key, item in pending.items() if item["proposal"]["action"] != proposal["action"]}
    pending[incident_id] = {"proposal": proposal, "signals": signals, "created_at": datetime.now(UTC).isoformat()}
    path.write_text(json.dumps(pending, indent=2) + "\n", encoding="utf-8")


def get_pending() -> dict:
    path = Path(PENDING_PATH)
    return json.loads(path.read_text()) if path.exists() else {}


def _run_once(mode: str) -> dict:
    metrics = observe()
    # The reactive baseline is alert-only: no prediction, diagnosis or action.
    reactive = mode == "reactive"
    failure_probability = None if reactive else forecast(metrics)
    reasons = anomaly_reasons(metrics)
    # The baseline stays metric-only, as plain threshold alerting would be.
    logs = [] if reactive else recent_logs(20)
    metric_reasons = len(reasons)
    reasons += log_signals(logs)
    trend = None if reactive else memory_forecast()
    if trend:
        reasons.append(f"Forecast: memory reaches the alert threshold in about {trend['seconds_to_threshold']} seconds")
    if failure_probability is not None and failure_probability >= 0.8:
        reasons.append("trained model predicts failure within its configured horizon")
    arm = {"mode": mode, "dry_run": DRY_RUN}
    record("telemetry_observed", {**arm, "metrics": metrics, "failure_probability": failure_probability, "anomaly_reasons": reasons}, AUDIT_PATH)
    if not reasons:
        return {"healthy": True, "metrics": metrics, "failure_probability": failure_probability, "anomaly_reasons": []}
    incident_id = str(uuid.uuid4())
    incident = {"incident_id": incident_id, "observed_at": datetime.now(UTC).isoformat(),
                "metrics": metrics, "memory_limit_bytes": MEMORY_LIMIT, "memory_alert_ratio": MEMORY_ALERT_RATIO,
                "cpu_limit_cores": CPU_LIMIT_CORES,
                "failure_probability": failure_probability,
                "anomaly_reasons": reasons, **arm}
    if reactive:
        record("incident_detected", incident, AUDIT_PATH)
        notify.detected(incident)
        return {"healthy": False, **incident}
    incident["logs"] = logs
    if trend:
        incident["memory_forecast"] = trend
    if metrics["memory_bytes"] >= MEMORY_LIMIT * MEMORY_ALERT_RATIO:
        incident["memory_bytes_two_minutes_ago"] = query_prometheus(MEMORY_EARLIER_QUERY)
    release = recent_release()
    if release:
        incident["recent_release"] = release
    record("incident_detected", incident, AUDIT_PATH)
    # Line counts change every cycle, so only the kind of signal is compared.
    urgency = None if not trend else "imminent" if trend["seconds_to_threshold"] <= ACT_SECONDS else "approaching"
    key = (tuple(reasons[:metric_reasons]), len(reasons) > metric_reasons, urgency, release["image"] if release else None)
    proposal = _reuse("diagnosis", key, lambda: diagnose(incident))
    record("diagnosis", {"incident_id": incident_id, "source": proposal.diagnosis_source, "model": proposal.model, **proposal.model_dump()}, AUDIT_PATH)
    replicas = current_replicas() if proposal.action == "scale" else 1
    decision = POLICY.evaluate(proposal, current_replicas=replicas, rollback_available=release is not None)
    if DECIDER_ENABLED and decision.allowed:
        opinion = _reuse("review", (*key, proposal.action), lambda: review(incident, proposal))
        record("decision_review", {"incident_id": incident_id, **opinion}, AUDIT_PATH)
        try:
            org = load_org_policy()
        except ValueError:
            org = OrgPolicy()  # The policy engine has already failed closed on this.
        if opinion["status"] == "unavailable":
            if org.when_second_opinion_missing == "approval":
                decision = PolicyDecision(False, True, "Secondary validation unavailable; approval required")
        elif opinion["probability"] < org.second_opinion_min:
            decision = PolicyDecision(False, True, "Secondary validation did not support this action; approval required")
    record("policy_decision", {"incident_id": incident_id, **decision.__dict__}, AUDIT_PATH)
    result = {"healthy": False, **incident, "proposal": proposal.model_dump(), "decision": decision.__dict__}
    notify.detected(incident, proposal, decision)
    if decision.requires_approval:
        _save_pending(incident_id, proposal.model_dump(), metrics)
        result["approval_required"] = True
        return result
    if not decision.allowed:
        return result
    execution = execute(proposal.action, proposal.target, proposal.replicas)
    record("execution", {"incident_id": incident_id, **execution}, AUDIT_PATH)
    if not execution.get("dry_run"):
        POLICY.mark_executed(proposal.target)
    result["execution"] = execution
    if execution.get("rolled_back_from"):
        suggest.request(incident_id, execution["rolled_back_from"], proposal.cause, incident["logs"])
    result["verification"] = {"verified": False, "status": "not_run_dry_run"} if DRY_RUN else verify_recovery(metrics, settle_seconds=SETTLE_SECONDS)
    record("verification", {"incident_id": incident_id, **result["verification"]}, AUDIT_PATH)
    notify.report(incident_id, proposal, execution, result["verification"], incident["observed_at"])
    return result


def run_once(mode: str = MONITOR_MODE) -> dict:
    if mode not in MONITOR_MODES:
        raise ValueError(f"Unknown monitor mode: {mode}")
    if settling():
        return {"healthy": None, "settling_after_reset": True}
    # API and monitor may be separate processes; hold one transaction lock so
    # two incidents cannot race policy evaluation/cooldown/action updates.
    with control_lock():
        return _run_once(mode)


def _approve(incident_id: str) -> dict:
    pending = get_pending()
    if incident_id not in pending:
        raise KeyError("No pending incident with that ID")
    entry = pending[incident_id]
    proposal = RecoveryProposal.model_validate(entry["proposal"])
    replicas = current_replicas() if proposal.action == "scale" else 1
    decision = POLICY.evaluate(proposal, current_replicas=replicas, human_approved=True,
                               rollback_available=recent_release() is not None)
    record("human_approval", {"incident_id": incident_id, "proposal": proposal.model_dump(), "decision": decision.__dict__}, AUDIT_PATH)
    if not decision.allowed:
        raise PermissionError(decision.reason)
    execution = execute(proposal.action, proposal.target, proposal.replicas)
    record("execution", {"incident_id": incident_id, **execution}, AUDIT_PATH)
    if not execution.get("dry_run"):
        POLICY.mark_executed(proposal.target)
    if execution.get("rolled_back_from"):
        suggest.request(incident_id, execution["rolled_back_from"], proposal.cause, proposal.evidence)
    verification = {"verified": False, "status": "not_run_dry_run"} if DRY_RUN else verify_recovery(entry["signals"], settle_seconds=SETTLE_SECONDS)
    record("verification", {"incident_id": incident_id, **verification}, AUDIT_PATH)
    notify.report(incident_id, proposal, execution, verification, entry.get("created_at"))
    pending.pop(incident_id)
    Path(PENDING_PATH).write_text(json.dumps(pending, indent=2) + "\n", encoding="utf-8")
    return {"incident_id": incident_id, "decision": decision.__dict__, "execution": execution, "verification": verification}


def approve(incident_id: str) -> dict:
    if MONITOR_MODE == "reactive":
        raise PermissionError("Recovery is disabled in the reactive baseline mode")
    with control_lock():
        return _approve(incident_id)


def run_forever(interval: int, mode: str = MONITOR_MODE) -> None:
    while True:
        try:
            print(json.dumps(run_once(mode), default=str), flush=True)
        except Exception as exc:  # noqa: BLE001 — log a failed monitor cycle and keep the loop alive.
            record("observer_error", {"error": str(exc)}, AUDIT_PATH)
            print(json.dumps({"error": str(exc)}), flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=10)
    parser.add_argument("--approve", help="Explicitly approve and execute an incident ID")
    parser.add_argument("--mode", choices=MONITOR_MODES, default=MONITOR_MODE, help="reactive = alert-only baseline")
    args = parser.parse_args()
    if args.approve:
        print(json.dumps(approve(args.approve), indent=2))
    elif args.once:
        print(json.dumps(run_once(args.mode), indent=2))
    else:
        run_forever(max(5, args.interval), args.mode)
