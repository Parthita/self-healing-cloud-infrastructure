import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from .config import COOLDOWN_SECONDS, MAX_REPLICAS, MIN_CONFIDENCE
from .rca import RecoveryProposal


@dataclass
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str

class PolicyEngine:
    ALLOWED_ACTIONS: ClassVar[set[str]] = {"restart", "scale", "rollback", "none"}

    def __init__(self, min_confidence=MIN_CONFIDENCE, max_replicas=MAX_REPLICAS, cooldown_seconds=COOLDOWN_SECONDS, state_path="data/policy_state.json"):
        self.min_confidence = max(0.75, min_confidence)
        self.max_replicas = min(4, max(1, max_replicas))
        self.cooldown_seconds = max(120, cooldown_seconds)
        self.state_path = Path(state_path)
        if self.state_path.exists():
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.last_action_at = {target: datetime.fromisoformat(value) for target, value in saved.items()}
        else:
            self.last_action_at = {}

    def _reload_state(self):
        if self.state_path.exists():
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.last_action_at = {target: datetime.fromisoformat(value) for target, value in saved.items()}
        else:
            # A removed state file is a deliberate reset, also for a running monitor.
            self.last_action_at = {}

    def evaluate(self, proposal: RecoveryProposal, current_replicas: int = 1, human_approved: bool = False, rollback_available: bool = False) -> PolicyDecision:
        self._reload_state()
        if proposal.action not in self.ALLOWED_ACTIONS:
            return PolicyDecision(False, False, "Action is not allowlisted")
        if proposal.action == "none":
            return PolicyDecision(False, False, "No recovery action proposed")
        if proposal.target != "demo-app":
            return PolicyDecision(False, False, "Target is outside the configured allowlist")
        if proposal.action == "scale":
            if proposal.replicas <= current_replicas:
                return PolicyDecision(False, False, "Scale-down and no-op replica changes are disabled")
            if current_replicas >= self.max_replicas or proposal.replicas > self.max_replicas:
                return PolicyDecision(False, False, "Replica ceiling reached")
        previous = self.last_action_at.get(proposal.target)
        now = datetime.now(UTC)
        if previous and (now - previous).total_seconds() < self.cooldown_seconds:
            return PolicyDecision(False, False, "Cooldown active")
        if proposal.action == "rollback" and not rollback_available:
            return PolicyDecision(False, False, "Rollback is disabled until a known-good revision is configured")
        if proposal.confidence < self.min_confidence and not human_approved:
            return PolicyDecision(False, True, "Confidence below autonomous-action threshold; human approval required")
        if human_approved and proposal.confidence < self.min_confidence:
            return PolicyDecision(True, False, "Human approval recorded; hard policy checks passed")
        return PolicyDecision(True, False, "Policy checks passed")

    def mark_executed(self, target: str):
        self.last_action_at[target] = datetime.now(UTC)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        temporary.write_text(json.dumps({key: value.isoformat() for key, value in self.last_action_at.items()}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)
