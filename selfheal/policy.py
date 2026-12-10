from dataclasses import dataclass
from datetime import datetime, timezone
from .rca import RecoveryProposal

@dataclass
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str

class PolicyEngine:
    ALLOWED_ACTIONS = {"restart", "scale", "rollback", "none"}

    def __init__(self, min_confidence=0.75, max_replicas=4, cooldown_seconds=120):
        self.min_confidence = min_confidence
        self.max_replicas = max_replicas
        self.cooldown_seconds = cooldown_seconds
        self.last_action_at = {}

    def evaluate(self, proposal: RecoveryProposal, current_replicas: int = 2) -> PolicyDecision:
        if proposal.action not in self.ALLOWED_ACTIONS:
            return PolicyDecision(False, False, "Action is not allowlisted")
        if proposal.action == "none":
            return PolicyDecision(False, False, "No recovery action proposed")
        if proposal.target != "demo-app":
            return PolicyDecision(False, False, "Target is outside the configured allowlist")
        if proposal.action == "scale" and current_replicas >= self.max_replicas:
            return PolicyDecision(False, False, "Replica ceiling reached")
        previous = self.last_action_at.get(proposal.target)
        now = datetime.now(timezone.utc)
        if previous and (now - previous).total_seconds() < self.cooldown_seconds:
            return PolicyDecision(False, False, "Cooldown active")
        if proposal.confidence < self.min_confidence:
            return PolicyDecision(False, True, "Confidence below autonomous-action threshold")
        return PolicyDecision(True, False, "Policy checks passed")

    def mark_executed(self, target: str):
        self.last_action_at[target] = datetime.now(timezone.utc)
