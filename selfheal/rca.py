import json
from typing import Literal

import requests
from pydantic import BaseModel, Field

from .config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_ENABLED,
    LLM_MODEL,
    LLM_REASONING_EFFORT,
    LLM_TIMEOUT_SECONDS,
    MEMORY_ALERT_RATIO,
)


class RecoveryProposal(BaseModel):
    cause: str
    evidence: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    action: Literal["restart", "scale", "rollback", "none"]
    target: str
    rationale: str
    replicas: int = Field(default=2, ge=1, le=4)
    diagnosis_source: Literal["llm", "rules"] = "rules"
    model: str | None = None

def diagnose_with_rules(incident: dict) -> RecoveryProposal:
    """Explain measured symptoms with a bounded deterministic rule set."""
    metrics = incident.get("metrics", {})
    release = incident.get("recent_release")
    statuses = incident.get("pod_statuses") or []
    pull_errors = [s for s in statuses if s.get("reason") in {"ImagePullBackOff", "ErrImagePull"}]
    if release and pull_errors:
        return RecoveryProposal(
            cause=f"Container image pull failed after release {release['image']} was deployed",
            evidence=[f"recent_release={release['image']}", f"pod_status={pull_errors[0]['reason']}"],
            confidence=0.88, action="rollback", target="demo-app",
            rationale=f"Restore the last healthy image, {release['previous_image']}, then verify recovery.", diagnosis_source="rules",
        )
    oom = [s for s in statuses if s.get("reason") == "OOMKilled"]
    if oom:
        return RecoveryProposal(
            cause="Container was terminated by the kernel OOM killer",
            evidence=[f"pod_status={oom[0]['reason']}", f"exit_code={oom[0].get('exit_code', 137)}"],
            confidence=0.85, action="restart", target="demo-app",
            rationale="Restart the deployment to clear retained process memory and verify healthy traffic.", diagnosis_source="rules",
        )
    if release and metrics.get("http_5xx_per_second", 0) > 0.1:
        errors = [line for line in incident.get("logs") or [] if "Error" in line]
        return RecoveryProposal(
            cause=f"Errors started after release {release['image']} was deployed",
            evidence=[f"http_5xx_per_second={metrics['http_5xx_per_second']}", f"recent_release={release['image']}", *errors[-1:]],
            confidence=0.86, action="rollback", target="demo-app",
            rationale=f"Restore the last healthy image, {release['previous_image']}, then verify recovery.", diagnosis_source="rules",
        )
    if metrics.get("replicas_available") == 0:
        return RecoveryProposal(
            cause="No application pods are running",
            evidence=["replicas_available=0.0"],
            confidence=0.9, action="scale", target="demo-app", replicas=2,
            rationale="Restore application pods, then verify that traffic is served.", diagnosis_source="rules",
        )
    stuck = [line for line in incident.get("logs") or [] if "pool exhausted" in line or "memory exhausted" in line]
    if stuck and metrics.get("http_5xx_per_second", 0) > 0.1:
        return RecoveryProposal(
            cause="The running process has exhausted a resource that it does not release",
            evidence=[f"http_5xx_per_second={metrics['http_5xx_per_second']}", stuck[-1]],
            confidence=0.8, action="restart", target="demo-app",
            rationale="A restart releases the held resource. Verify that errors cease.", diagnosis_source="rules",
        )
    if (metrics.get("cpu_cores", 0) >= incident.get("cpu_limit_cores", 0.5) * 0.9
            and metrics.get("http_requests_per_second", 0) >= 4):
        return RecoveryProposal(
            cause="CPU saturated while request traffic is high",
            evidence=[f"cpu_cores={metrics['cpu_cores']}", f"http_requests_per_second={metrics['http_requests_per_second']}"],
            confidence=0.8, action="scale", target="demo-app", replicas=3,
            rationale="Distribute the load across additional pods, then verify that CPU usage falls.", diagnosis_source="rules",
        )
    trend = incident.get("memory_forecast")
    if trend:
        imminent = trend["seconds_to_threshold"] <= 60
        return RecoveryProposal(
            cause="Memory is rising steadily and is forecast to reach the alert threshold",
            evidence=[f"seconds_to_threshold={trend['seconds_to_threshold']}", f"growth_mb_per_second={trend['growth_mb_per_second']}"],
            confidence=0.78 if imminent else 0.7, action="restart" if imminent else "none", target="demo-app",
            rationale=("A restart now prevents the failure." if imminent
                       else "No action yet; the trend will be re-evaluated."), diagnosis_source="rules",
        )
    if metrics.get("memory_bytes", 0) > incident.get("memory_limit_bytes", float("inf")) * incident.get("memory_alert_ratio", MEMORY_ALERT_RATIO):
        return RecoveryProposal(
            cause="Container memory is near its configured limit",
            evidence=[f"memory_bytes={metrics['memory_bytes']}", f"memory_limit_bytes={incident['memory_limit_bytes']}"],
            confidence=0.82, action="restart", target="demo-app",
            rationale="A controlled rollout replaces the affected process; verify service health afterward.", diagnosis_source="rules",
        )
    if metrics.get("pod_restarts", 0) >= 1 and metrics.get("http_5xx_per_second", 0) > 0.1:
        return RecoveryProposal(
            cause="Container restart activity coincides with elevated application errors",
            evidence=[f"pod_restarts={metrics['pod_restarts']}", f"http_5xx_per_second={metrics['http_5xx_per_second']}"],
            confidence=0.78, action="restart", target="demo-app",
            rationale="Restart churn and active errors indicate an unhealthy process; policy gates the bounded rollout and verification checks recovery.",
            diagnosis_source="rules",
        )
    if metrics.get("cpu_cores", 0) >= incident.get("cpu_limit_cores", 0.5) * 0.9:
        return RecoveryProposal(
            cause="Sustained CPU saturation near the configured container limit",
            evidence=[f"cpu_cores={metrics['cpu_cores']}", f"cpu_limit_cores={incident.get('cpu_limit_cores', 0.5)}"],
            confidence=0.65, action="none", target="demo-app",
            rationale="CPU saturation alone does not distinguish workload demand from a runaway process; preserve evidence and inspect before changing capacity.", diagnosis_source="rules",
        )
    if metrics.get("http_5xx_per_second", 0) > 0.1:
        return RecoveryProposal(
            cause="Application is returning HTTP 5xx responses",
            evidence=[f"http_5xx_per_second={metrics['http_5xx_per_second']}", "Metric evidence alone cannot identify a safe restart target"],
            confidence=0.35, action="none", target="demo-app",
            rationale="Preserve evidence and require investigation; no low-risk action is justified by this signal alone.", diagnosis_source="rules",
        )
    return RecoveryProposal(
        cause="Insufficient evidence for a specific root cause",
        evidence=["No configured signal crossed its diagnostic threshold"],
        confidence=0.2, action="none", target="demo-app",
        rationale="Escalate rather than guessing.", diagnosis_source="rules",
    )


def _diagnose_with_llm(incident: dict) -> RecoveryProposal:
    """Ask an OpenAI-compatible chat endpoint for a typed proposal, never an action."""
    if not LLM_API_KEY:
        raise RuntimeError("LLM is enabled but LLM_API_KEY/OPENAI_API_KEY is not configured")
    packet = {
        "incident_id": incident.get("incident_id"),
        "observed_at": incident.get("observed_at"),
        "metrics": incident.get("metrics", {}),
        "limits": {
            "memory_limit_bytes": incident.get("memory_limit_bytes"),
            "memory_alert_ratio": incident.get("memory_alert_ratio", MEMORY_ALERT_RATIO),
            "cpu_limit_cores": incident.get("cpu_limit_cores"),
        },
        "anomaly_reasons": incident.get("anomaly_reasons", []),
        "logs": (incident.get("logs") or [])[-20:],
        "pod_statuses": incident.get("pod_statuses") or [],
        "recent_release": incident.get("recent_release"),
        "memory_bytes_two_minutes_ago": incident.get("memory_bytes_two_minutes_ago"),
        "memory_forecast": incident.get("memory_forecast"),
    }
    allowed_evidence = {
        f"{key}={value}"
        for group in (packet["metrics"], packet["limits"])
        for key, value in group.items()
        if value is not None
    }
    allowed_evidence.update(str(value) for value in packet["anomaly_reasons"])
    allowed_evidence.update(str(value) for value in packet["logs"])
    if packet["memory_bytes_two_minutes_ago"] is not None:
        allowed_evidence.add(f"memory_bytes_two_minutes_ago={packet['memory_bytes_two_minutes_ago']}")
    allowed_evidence.update(f"{key}={value}" for key, value in (packet["memory_forecast"] or {}).items())
    for status in packet["pod_statuses"]:
        if status.get("reason"):
            allowed_evidence.add(f"pod_status={status['reason']}")
        if status.get("exit_code") is not None:
            allowed_evidence.add(f"exit_code={status['exit_code']}")
    if packet["recent_release"]:
        allowed_evidence.add(f"recent_release={packet['recent_release']['image']}")
    schema = {
        "type": "object",
        "properties": {
            "cause": {"type": "string"},
            "evidence": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "action": {"type": "string", "enum": ["restart", "scale", "rollback", "none"]},
            "target": {"type": "string", "enum": ["demo-app"]},
            "rationale": {"type": "string"},
            "replicas": {"type": "integer", "minimum": 1, "maximum": 4},
        },
        "required": ["cause", "evidence", "confidence", "action", "target", "rationale", "replicas"],
        "additionalProperties": False,
    }
    request_body = {
        "model": LLM_MODEL,
        "temperature": 0,
        "max_tokens": 4000,  # Reasoning tokens count against this.
        "response_format": {"type": "json_schema", "json_schema": {"name": "recovery_proposal", "strict": True, "schema": schema}},
        "messages": [
            {"role": "system", "content": (
                "You are the root-cause analyst in a Kubernetes self-healing system. "
                "Analyze only the supplied incident packet. Return JSON matching the schema. "
                "Each evidence item must exactly match a supplied key=value fact, anomaly reason, or log line. "
                "Do not invent observations or paraphrase evidence. "
                "You may only propose an action; you cannot execute tools or commands. "
                "Use target demo-app. Prefer action none when evidence does not justify recovery. "
                "Use restart for a recoverable fault held inside the running process: memory at the alert "
                "threshold (it will be killed at the limit, and growth from two minutes ago indicates a leak), "
                "or logs showing exhausted or stuck connections, threads or other resources. "
                "Use scale with replicas 3 when CPU is saturated while request traffic is high, "
                "and scale with replicas 2 when replicas_available is 0. "
                "If logs only warn and nothing is failing yet, explain the risk and use none. "
                "memory_forecast is a straight-line trend estimate. If seconds_to_threshold is 60 or less, propose "
                "restart to prevent the failure; if it is higher, warn and use none. "
                "Use rollback only when recent_release is present and errors point to that release. "
                "In cause and rationale, name the code error if the logs contain one; otherwise do not mention logs lacking errors. "
                "Write both in formal, concise, complete sentences suitable for an operations report."
            )},
            {"role": "user", "content": json.dumps(packet, separators=(",", ":"))},
        ],
    }
    if "openrouter.ai" in LLM_BASE_URL:
        request_body["reasoning"] = {"effort": LLM_REASONING_EFFORT}
    response = requests.post(
        f"{LLM_BASE_URL}/chat/completions",
        headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"},
        json=request_body,
        timeout=LLM_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    message = response.json()["choices"][0]["message"]
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM returned no final content")
    proposal = RecoveryProposal.model_validate_json(content)
    # The policy/executor remain authoritative; reject proposals outside the demo target.
    if proposal.target != "demo-app":
        raise ValueError("LLM proposed a target outside the demo allowlist")
    # A quoted part of a supplied log line counts; anything else is invented.
    log_lines = [str(line) for line in packet["logs"]]
    if any(item not in allowed_evidence and not (len(item) >= 15 and any(item in line for line in log_lines)) for item in proposal.evidence):
        raise ValueError("LLM cited evidence that is not present in the incident packet")
    return proposal.model_copy(update={"diagnosis_source": "llm", "model": LLM_MODEL})


def diagnose(incident: dict) -> RecoveryProposal:
    """Use the configured LLM for diagnosis; fall back to explicit deterministic rules."""
    if LLM_ENABLED:
        exc = None
        for attempt in (1, 2):  # Free model routes sometimes return an unusable first answer.
            try:
                return _diagnose_with_llm(incident)
            except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as error:
                exc = error
        if exc:
            fallback = diagnose_with_rules(incident)
            return fallback.model_copy(update={"rationale": f"{fallback.rationale} LLM unavailable; deterministic fallback used ({type(exc).__name__})."})
    return diagnose_with_rules(incident)


if __name__ == "__main__":
    sample = {
        "incident_id": "demo-incident",
        "observed_at": "local-demo",
        "metrics": {"memory_bytes": 251658240, "cpu_cores": 0.21, "pod_restarts": 0, "http_5xx_per_second": 0.0},
        "memory_limit_bytes": 268435456,
        "memory_alert_ratio": MEMORY_ALERT_RATIO,
        "cpu_limit_cores": 0.5,
        "anomaly_reasons": [f"memory usage at or above {MEMORY_ALERT_RATIO:.0%} of the demo container limit"],
        "logs": [],
    }
    print(diagnose(sample).model_dump_json(indent=2))
