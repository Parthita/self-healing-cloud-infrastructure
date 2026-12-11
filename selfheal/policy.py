import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from .config import (
    COOLDOWN_SECONDS,
    MAX_REPLICAS,
    MIN_CONFIDENCE,
    SCALE_DOWN_COOLDOWN_SECONDS,
)
from .org_policy import ActionModes, OrgPolicy, load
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

    def evaluate(self, proposal: RecoveryProposal, current_replicas: int = 1, human_approved: bool = False, rollback_available: bool = False, sustained_idle: bool = False) -> PolicyDecision:
        self._reload_state()
        # Read on every decision, so a saved change applies without a restart.
        try:
            org, unreadable = load(), False
        except ValueError:
            org, unreadable = OrgPolicy(actions=ActionModes(restart="approval", scale="approval", rollback="approval")), True
        min_confidence = max(self.min_confidence, org.min_confidence)
        max_replicas = min(self.max_replicas, org.max_replicas)
        cooldown_seconds = max(self.cooldown_seconds, org.cooldown_seconds)
        if proposal.action not in self.ALLOWED_ACTIONS:
            return PolicyDecision(False, False, "Action is not allowlisted")
        if proposal.action == "none":
            return PolicyDecision(False, False, "No recovery action proposed")
        if proposal.target != "demo-app":
            return PolicyDecision(False, False, "Target is outside the configured allowlist")
        mode = getattr(org.actions, proposal.action)
        if mode == "blocked":
            return PolicyDecision(False, False, f"Blocked by organisation policy: {proposal.action}")
        if proposal.action == "scale":
            if proposal.replicas == current_replicas:
                return PolicyDecision(False, False, "No-op replica changes are disabled")
            if proposal.replicas < current_replicas:
                # Measured idleness is required; a diagnosis alone cannot remove pods.
                if not sustained_idle or proposal.replicas != 1:
                    return PolicyDecision(False, False, "Scale-down is allowed only to one pod after sustained low load")
                cooldown_seconds = max(cooldown_seconds, SCALE_DOWN_COOLDOWN_SECONDS)
            elif current_replicas >= max_replicas or proposal.replicas > max_replicas:
                return PolicyDecision(False, False, "Replica ceiling reached")
        previous = self.last_action_at.get(proposal.target)
        now = datetime.now(UTC)
        if previous and (now - previous).total_seconds() < cooldown_seconds:
            return PolicyDecision(False, False, "Cooldown period active")
        if proposal.action == "rollback" and not rollback_available:
            return PolicyDecision(False, False, "Rollback is disabled until a known-good revision is configured")
        if mode == "approval" and not human_approved:
            reason = "Saved policy could not be read; approval required" if unreadable else f"Organisation policy requires approval: {proposal.action}"
            return PolicyDecision(False, True, reason)
        if proposal.confidence < min_confidence and not human_approved:
            return PolicyDecision(False, True, "Confidence below autonomous-action threshold; human approval required")
        if human_approved:
            return PolicyDecision(True, False, "Approved by operator; all policy limits satisfied")
        return PolicyDecision(True, False, "All policy checks passed")

    def mark_executed(self, target: str):
        self.last_action_at[target] = datetime.now(UTC)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        temporary.write_text(json.dumps({key: value.isoformat() for key, value in self.last_action_at.items()}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)
