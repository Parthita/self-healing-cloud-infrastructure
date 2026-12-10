from typing import Literal
from pydantic import BaseModel, Field

class RecoveryProposal(BaseModel):
    cause: str
    evidence: list[str] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    action: Literal["restart", "scale", "rollback", "none"]
    target: str
    rationale: str

def mock_diagnose(incident: dict) -> RecoveryProposal:
    # Deterministic fallback. Replace with an API adapter, keeping this schema.
    metrics = incident.get("metrics", {})
    if metrics.get("pod_restarts", 0) and metrics["pod_restarts"] > 0:
        return RecoveryProposal(
            cause="Pod instability or repeated container termination",
            evidence=["pod_restarts is above zero"],
            confidence=0.65, action="restart", target="demo-app",
            rationale="Mock diagnosis based on restart telemetry; verify before execution.",
        )
    return RecoveryProposal(
        cause="Insufficient evidence for a specific root cause",
        evidence=["No decisive metric signal was supplied"],
        confidence=0.2, action="none", target="demo-app",
        rationale="Escalate rather than guessing.",
    )
