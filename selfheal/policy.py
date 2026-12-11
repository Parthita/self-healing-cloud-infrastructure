import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar

from .config import (
    CIRCUIT_BREAKER_THRESHOLD,
    COOLDOWN_SECONDS,
    MAX_ACTIONS_PER_HOUR,
    MAX_REPLICAS,
    MIN_CONFIDENCE,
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

    def __init__(
        self,
        min_confidence=MIN_CONFIDENCE,
        max_replicas=MAX_REPLICAS,
        cooldown_seconds=COOLDOWN_SECONDS,
        state_path="data/policy_state.json",
        max_actions_per_hour=MAX_ACTIONS_PER_HOUR,
        circuit_breaker_threshold=CIRCUIT_BREAKER_THRESHOLD,
    ):
        self.min_confidence = max(0.75, min_confidence)
        self.max_replicas = min(4, max(1, max_replicas))
        self.cooldown_seconds = max(120, cooldown_seconds)
        self.max_actions_per_hour = min(10, max(1, max_actions_per_hour))
        self.circuit_breaker_threshold = min(5, max(2, circuit_breaker_threshold))
        self.state_path = Path(state_path)
        self.last_action_at: dict[str, datetime] = {}
        self.action_history: dict[str, list[datetime]] = {}
        self.consecutive_failures: dict[str, int] = {}
        self.circuit_open: dict[str, bool] = {}
        self._reload_state()

    def _reload_state(self):
        self.last_action_at = {}
        self.action_history = {}
        self.consecutive_failures = {}
        self.circuit_open = {}
        if not self.state_path.exists():
            # A removed state file is a deliberate reset, also for a running monitor.
            return
        saved = json.loads(self.state_path.read_text(encoding="utf-8"))
        for target, value in saved.items():
            if isinstance(value, str):
                ts = datetime.fromisoformat(value)
                self.last_action_at[target] = ts
                self.action_history[target] = [ts]
            elif isinstance(value, dict):
                if value.get("last_action_at"):
                    self.last_action_at[target] = datetime.fromisoformat(value["last_action_at"])
                self.action_history[target] = [
                    datetime.fromisoformat(ts) for ts in value.get("action_history", [])
                ]
                self.consecutive_failures[target] = int(value.get("consecutive_failures", 0))
                self.circuit_open[target] = bool(value.get("circuit_open", False))

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        targets = (
            set(self.last_action_at)
            | set(self.action_history)
            | set(self.consecutive_failures)
            | set(self.circuit_open)
        )
        payload = {}
        for target in sorted(targets):
            last = self.last_action_at.get(target)
            payload[target] = {
                "last_action_at": last.isoformat() if last else None,
                "action_history": [ts.isoformat() for ts in self.action_history.get(target, [])],
                "consecutive_failures": self.consecutive_failures.get(target, 0),
                "circuit_open": self.circuit_open.get(target, False),
            }
        temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    def _recent_actions(self, target: str, now: datetime) -> list[datetime]:
        cutoff = now - timedelta(hours=1)
        return [ts for ts in self.action_history.get(target, []) if ts >= cutoff]

    def evaluate(
        self,
        proposal: RecoveryProposal,
        current_replicas: int = 1,
        human_approved: bool = False,
        rollback_available: bool = False,
        sustained_idle: bool = False,
    ) -> PolicyDecision:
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
        scale_down = proposal.action == "scale" and proposal.replicas < current_replicas
        if proposal.action == "scale":
            scale_down_ok = sustained_idle and proposal.replicas == 1 and current_replicas > 1
            if proposal.replicas <= current_replicas and not scale_down_ok:
                return PolicyDecision(False, False, "Scale-down and no-op replica changes are disabled")
            if not scale_down_ok and (current_replicas >= max_replicas or proposal.replicas > max_replicas):
                return PolicyDecision(False, False, "Replica ceiling reached")
        previous = self.last_action_at.get(proposal.target)
        now = datetime.now(UTC)
        effective_cooldown = max(cooldown_seconds, 300) if scale_down else cooldown_seconds
        if previous and (now - previous).total_seconds() < effective_cooldown:
            return PolicyDecision(False, False, "Cooldown period active")
        if proposal.action == "rollback" and not rollback_available:
            return PolicyDecision(False, False, "Rollback is disabled until a known-good revision is configured")
        if self.circuit_open.get(proposal.target) and not human_approved:
            failures = self.consecutive_failures.get(proposal.target, self.circuit_breaker_threshold)
            return PolicyDecision(
                False,
                True,
                f"Circuit breaker open after {failures} consecutive unresolved recoveries; human approval required",
            )
        recent = self._recent_actions(proposal.target, now)
        if len(recent) >= self.max_actions_per_hour and not human_approved:
            return PolicyDecision(
                False,
                True,
                f"Hourly action budget reached ({len(recent)}/{self.max_actions_per_hour} actions in the last hour); human approval required",
            )
        if mode == "approval" and not human_approved:
            reason = (
                "Saved policy could not be read; approval required"
                if unreadable
                else f"Organisation policy requires approval: {proposal.action}"
            )
            return PolicyDecision(False, True, reason)
        if proposal.confidence < min_confidence and not human_approved:
            return PolicyDecision(False, True, "Confidence below autonomous-action threshold; human approval required")
        if human_approved:
            return PolicyDecision(True, False, "Approved by operator; all policy limits satisfied")
        return PolicyDecision(True, False, "All policy checks passed")

    def mark_executed(self, target: str):
        self._reload_state()
        now = datetime.now(UTC)
        self.last_action_at[target] = now
        self.action_history[target] = [*self._recent_actions(target, now), now]
        self._save_state()

    def record_verification(self, target: str, verified: bool) -> None:
        self._reload_state()
        if verified:
            self.consecutive_failures[target] = 0
            self.circuit_open[target] = False
        else:
            failures = self.consecutive_failures.get(target, 0) + 1
            self.consecutive_failures[target] = failures
            if failures >= self.circuit_breaker_threshold:
                self.circuit_open[target] = True
        self._save_state()

    def reset_circuit_breaker(self, target: str) -> None:
        self._reload_state()
        self.consecutive_failures[target] = 0
        self.circuit_open[target] = False
        self._save_state()
