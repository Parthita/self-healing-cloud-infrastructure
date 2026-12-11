"""Live observation and incident orchestration for a local Prometheus + Kubernetes demo."""
from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from . import notify, risk, suggest
from .anomaly import live_assessment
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
from .executor import current_replicas, execute, pod_statuses, recent_logs
from .forecast import ACT_SECONDS, memory_forecast
from .org_policy import OrgPolicy
from .org_policy import load as load_org_policy
from .policy import PolicyDecision, PolicyEngine
from .rca import RecoveryProposal, diagnose
from .release import generation, recent_release, settling
from .scaling import sustained_low_load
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
_model_warned = {"active": False}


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


def _model_opinion(mode: str) -> dict:
    """The trained model only informs the operator: it is not a reason to diagnose or act."""
    assessment = None if mode == "reactive" else live_assessment()
    if assessment is None:
        return {}
    # One audit entry when a warning starts, not one for every cycle it lasts.
    if assessment["abnormal"] and not _model_warned["active"]:
        record("model_warning", {"score": assessment["score"]}, AUDIT_PATH)
    _model_warned["active"] = assessment["abnormal"]
    return {"model": assessment}


def log_signals(logs: list[str]) -> list[str]:
    """Cheap first pass over the log stream; the model only reads flagged windows."""
    hits = [line for line in logs if LOG_SIGNALS.search(line)]
    noun = "line" if len(hits) == 1 else "lines"
    return [f"{len(hits)} warning or error {noun} in the application logs"] if hits else []


def pod_status_reasons(statuses: list[dict]) -> list[str]:
    """Translate Kubernetes container waiting/termination states into anomaly reasons."""
    reasons = []
    for item in statuses:
        reason = item.get("reason")
        pod = item.get("pod", "demo-app")
        exit_code = item.get("exit_code")
        if reason == "OOMKilled":
            reasons.append(f"Container in pod {pod} was OOMKilled (exit code {exit_code or 137})")
        elif reason in {"ImagePullBackOff", "ErrImagePull"}:
            reasons.append(f"Pod {pod} failed to pull container image ({reason})")
        elif reason:
            reasons.append(f"Pod {pod} container state is {reason}")
    return reasons


def _save_pending(incident_id: str, proposal: dict, signals: dict) -> tuple[str, bool]:
    """Keep one open request per action. Returns its ID and whether it is new."""
    path = Path(PENDING_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = get_pending()
    same = (proposal["action"], proposal["replicas"])
    # The same request keeps its ID, so it can still be approved after later cycles.
    existing = next((key for key, item in pending.items()
                     if (item["proposal"]["action"], item["proposal"]["replicas"]) == same), None)
    created = pending[existing]["created_at"] if existing else datetime.now(UTC).isoformat()
    pending = {key: item for key, item in pending.items() if item["proposal"]["action"] != proposal["action"]}
    pending[existing or incident_id] = {"proposal": proposal, "signals": signals, "created_at": created}
    path.write_text(json.dumps(pending, indent=2) + "\n", encoding="utf-8")
    return existing or incident_id, existing is None


def get_pending() -> dict:
    path = Path(PENDING_PATH)
    return json.loads(path.read_text()) if path.exists() else {}


def _run_once(mode: str) -> dict:
    seen = generation()  # A reset or release from here on makes this cycle stale.
    metrics = observe()
    # The reactive baseline is alert-only: no prediction, diagnosis or action.
    reactive = mode == "reactive"
    reasons = anomaly_reasons(metrics)
    # The baseline stays metric-only, as plain threshold alerting would be.
    logs = [] if reactive else recent_logs(20)
    statuses = [] if reactive else pod_statuses()
    metric_reasons = len(reasons)
    reasons += log_signals(logs)
    reasons += pod_status_reasons(statuses)
    trend = None if reactive else memory_forecast()
    if trend:
        reasons.append(f"Forecast: memory reaches the alert threshold in about {trend['seconds_to_threshold']} seconds")
    arm = {"mode": mode, "dry_run": DRY_RUN}
    opinion = _model_opinion(mode)
    record("telemetry_observed", {**arm, **opinion, "metrics": metrics, "anomaly_reasons": reasons}, AUDIT_PATH)
    if not reactive:
        risk.request(metrics, logs, trend, opinion.get("model"))
    if not reasons:
        result = {"healthy": True, "metrics": metrics, "anomaly_reasons": [], **opinion}
        scaled = None if reactive else _scale_back(metrics)
        if scaled:
            result["scale_down"] = scaled
        return result
    incident_id = str(uuid.uuid4())
    incident = {"incident_id": incident_id, "observed_at": datetime.now(UTC).isoformat(),
                "metrics": metrics, "memory_limit_bytes": MEMORY_LIMIT, "memory_alert_ratio": MEMORY_ALERT_RATIO,
                "cpu_limit_cores": CPU_LIMIT_CORES,
                "anomaly_reasons": reasons, **arm}
    if reactive:
        record("incident_detected", incident, AUDIT_PATH)
        notify.detected(incident)
        return {"healthy": False, **incident}
    incident["logs"] = logs
    if statuses:
        incident["pod_statuses"] = statuses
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
    status_key = tuple(sorted(item.get("reason", "") for item in statuses))
    key = (tuple(reasons[:metric_reasons]), len(reasons) > metric_reasons, status_key, urgency, release["image"] if release else None)
    proposal = _reuse("diagnosis", key, lambda: diagnose(incident))
    record("diagnosis", {"incident_id": incident_id, "source": proposal.diagnosis_source, "model": proposal.model, **proposal.model_dump()}, AUDIT_PATH)
    opinion = None
    # A preliminary check, so the second model is only asked about permitted actions.
    if DECIDER_ENABLED and _evaluate(proposal).allowed:
        opinion = _reuse("review", (*key, proposal.action), lambda: review(incident, proposal))
        record("decision_review", {"incident_id": incident_id, **opinion}, AUDIT_PATH)

    # Only the decision and the action are serialised. Diagnosis happened before
    # this and verification follows it, so neither blocks an operator's approval.
    execution = None
    with control_lock():
        if settling() or generation() != seen:
            decision = PolicyDecision(False, False, "Environment changed during analysis; observing again")
        else:
            decision = _second_opinion(_evaluate(proposal), opinion)
        record("policy_decision", {"incident_id": incident_id, **decision.__dict__}, AUDIT_PATH)
        if decision.requires_approval:
            _save_pending(incident_id, proposal.model_dump(), metrics)
        elif decision.allowed:
            execution = _carry_out(incident_id, proposal)

    result = {"healthy": False, **incident, "proposal": proposal.model_dump(), "decision": decision.__dict__}
    notify.detected(incident, proposal, decision)
    if decision.requires_approval:
        result["approval_required"] = True
    if execution is None:
        return result
    result["execution"] = execution
    if execution.get("rolled_back_from"):
        suggest.request(incident_id, execution["rolled_back_from"], proposal.cause, incident["logs"])
    result["verification"] = _verify(incident_id, metrics)
    notify.report(incident_id, proposal, execution, result["verification"], incident["observed_at"])
    return result


def _evaluate(proposal: RecoveryProposal, human_approved: bool = False) -> PolicyDecision:
    replicas = current_replicas() if proposal.action == "scale" else 1
    scale_down = proposal.action == "scale" and proposal.replicas < replicas
    return POLICY.evaluate(proposal, current_replicas=replicas, human_approved=human_approved,
                           rollback_available=recent_release() is not None,
                           sustained_idle=scale_down and sustained_low_load() is not None)


def _second_opinion(decision: PolicyDecision, opinion: dict | None) -> PolicyDecision:
    """The second model can hold back an allowed action, never permit one."""
    if opinion is None or not decision.allowed:
        return decision
    try:
        org = load_org_policy()
    except ValueError:
        org = OrgPolicy()  # The policy engine has already failed closed on this.
    if opinion["status"] == "unavailable":
        if org.when_second_opinion_missing == "approval":
            return PolicyDecision(False, True, "Secondary validation unavailable; approval required")
    elif opinion["probability"] < org.second_opinion_min:
        return PolicyDecision(False, True, "Secondary validation did not support this action; approval required")
    return decision


def _carry_out(incident_id: str, proposal: RecoveryProposal) -> dict:
    """Run a permitted action. The caller holds the control lock."""
    scale_down = proposal.action == "scale" and proposal.replicas < current_replicas()
    options = {"scale_down": True} if scale_down else {}
    execution = execute(proposal.action, proposal.target, proposal.replicas, **options)
    record("execution", {"incident_id": incident_id, **execution}, AUDIT_PATH)
    if not execution.get("dry_run"):
        POLICY.mark_executed(proposal.target)
    return execution


def _verify(incident_id: str, baseline: dict, target: str = "demo-app") -> dict:
    verification = ({"verified": False, "status": "not_run_dry_run"} if DRY_RUN
                    else verify_recovery(baseline, settle_seconds=SETTLE_SECONDS))
    if not DRY_RUN:
        POLICY.record_verification(target, bool(verification.get("verified")))
    record("verification", {"incident_id": incident_id, **verification}, AUDIT_PATH)
    return verification


def _scale_back(metrics: dict) -> dict | None:
    """Return to one pod once the extra capacity has been idle long enough."""
    if metrics.get("replicas_available", 0) <= 1:
        return None
    evidence = sustained_low_load()
    if evidence is None:
        return None
    seen = generation()
    proposal = RecoveryProposal(
        cause="Load has stayed low, so the added pods are no longer needed", evidence=evidence,
        confidence=0.9, action="scale", target="demo-app", replicas=1,
        rationale="Return to one pod, then verify that requests are still served.", diagnosis_source="rules",
    )
    incident_id = str(uuid.uuid4())
    execution = None
    with control_lock():
        if settling() or generation() != seen:
            return None
        decision = _evaluate(proposal)
        # Cooldown or a blocked action: stay quiet and look again later.
        if not decision.allowed and not decision.requires_approval:
            return None
        if decision.requires_approval:
            incident_id, new = _save_pending(incident_id, proposal.model_dump(), metrics)
            if not new:
                return {"incident_id": incident_id, "approval_required": True}
        record("diagnosis", {"incident_id": incident_id, "source": "rules", **proposal.model_dump()}, AUDIT_PATH)
        record("policy_decision", {"incident_id": incident_id, **decision.__dict__}, AUDIT_PATH)
        if decision.allowed:
            execution = _carry_out(incident_id, proposal)
    if execution is None:
        return {"incident_id": incident_id, "approval_required": True}
    return {"incident_id": incident_id, "execution": execution, "verification": _verify(incident_id, metrics)}


def run_once(mode: str = MONITOR_MODE) -> dict:
    if mode not in MONITOR_MODES:
        raise ValueError(f"Unknown monitor mode: {mode}")
    if settling():
        return {"healthy": None, "settling_after_reset": True}
    return _run_once(mode)


def approve(incident_id: str) -> dict:
    if MONITOR_MODE == "reactive":
        raise PermissionError("Recovery is disabled in the reactive baseline mode")
    # The lock covers checking, acting and closing the request, so it runs only once.
    with control_lock():
        pending = get_pending()
        if incident_id not in pending:
            raise KeyError("No pending incident with that ID")
        entry = pending[incident_id]
        proposal = RecoveryProposal.model_validate(entry["proposal"])
        decision = _evaluate(proposal, human_approved=True)
        record("human_approval", {"incident_id": incident_id, "proposal": proposal.model_dump(), "decision": decision.__dict__}, AUDIT_PATH)
        if not decision.allowed:
            raise PermissionError(decision.reason)
        execution = _carry_out(incident_id, proposal)
        pending.pop(incident_id)
        Path(PENDING_PATH).write_text(json.dumps(pending, indent=2) + "\n", encoding="utf-8")
    if execution.get("rolled_back_from"):
        suggest.request(incident_id, execution["rolled_back_from"], proposal.cause, proposal.evidence)
    if DRY_RUN:
        POLICY.reset_circuit_breaker(proposal.target)
    verification = _verify(incident_id, entry["signals"], proposal.target)
    notify.report(incident_id, proposal, execution, verification, entry.get("created_at"))
    return {"incident_id": incident_id, "decision": decision.__dict__, "execution": execution, "verification": verification}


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
