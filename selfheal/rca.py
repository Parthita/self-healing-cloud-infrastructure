from typing import Literal
from pydantic import BaseModel, Field

class RecoveryProposal(BaseModel):
    cause: str
    evidence: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    action: Literal["restart", "scale", "rollback", "none"]
    target: str
    rationale: str
    replicas: int = Field(default=2, ge=1, le=4)

def diagnose(incident: dict) -> RecoveryProposal:
    """Explain measured symptoms with a bounded deterministic rule set."""
    metrics = incident.get("metrics", {})
    if metrics.get("memory_bytes", 0) > incident.get("memory_limit_bytes", float("inf")) * 0.9:
        return RecoveryProposal(
            cause="Container memory is near its configured limit",
            evidence=[f"memory_bytes={metrics['memory_bytes']}", f"memory_limit_bytes={incident['memory_limit_bytes']}"],
            confidence=0.82, action="restart", target="demo-app",
            rationale="A controlled rollout replaces the affected process; verify service health afterward.",
        )
    if metrics.get("cpu_cores", 0) >= incident.get("cpu_limit_cores", 0.5) * 0.9:
        return RecoveryProposal(
            cause="Sustained CPU saturation near the configured container limit",
            evidence=[f"cpu_cores={metrics['cpu_cores']}", f"cpu_limit_cores={incident.get('cpu_limit_cores', 0.5)}"],
            confidence=0.65, action="none", target="demo-app",
            rationale="CPU saturation alone does not distinguish workload demand from a runaway process; preserve evidence and inspect before changing capacity.",
        )
    if metrics.get("http_5xx_per_second", 0) > 0.1:
        return RecoveryProposal(
            cause="Application is returning HTTP 5xx responses",
            evidence=[f"http_5xx_per_second={metrics['http_5xx_per_second']}", "Metric evidence alone cannot identify a safe restart target"],
            confidence=0.35, action="none", target="demo-app",
            rationale="Preserve evidence and require investigation; no low-risk action is justified by this signal alone.",
        )
    return RecoveryProposal(
        cause="Insufficient evidence for a specific root cause",
        evidence=["No configured signal crossed its diagnostic threshold"],
        confidence=0.2, action="none", target="demo-app",
        rationale="Escalate rather than guessing.",
    )


mock_diagnose = diagnose
