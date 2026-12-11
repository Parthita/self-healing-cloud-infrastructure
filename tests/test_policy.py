from selfheal.policy import PolicyEngine
from selfheal.rca import RecoveryProposal


def engine_without_history():
    return PolicyEngine(state_path="data/test-never-written.json")


def proposal(confidence=0.9, action="restart", target="demo-app"):
    return RecoveryProposal(
        cause="test", evidence=["test signal"], confidence=confidence,
        action=action, target=target, rationale="test",
    )

def test_high_confidence_allowlisted_action_passes():
    result = engine_without_history().evaluate(proposal())
    assert result.allowed


def test_environment_policy_cannot_weaken_hard_limits(tmp_path):
    engine = PolicyEngine(min_confidence=0.1, max_replicas=20, cooldown_seconds=1, state_path=tmp_path / "policy.json")
    assert engine.min_confidence == 0.75
    assert engine.max_replicas == 4
    assert engine.cooldown_seconds == 120

def test_low_confidence_requires_approval():
    result = engine_without_history().evaluate(proposal(confidence=0.2))
    assert not result.allowed
    assert result.requires_approval
    assert engine_without_history().evaluate(proposal(confidence=0.2), human_approved=True).allowed

def test_unknown_target_is_rejected():
    result = engine_without_history().evaluate(proposal(target="kube-system"))
    assert not result.allowed


def test_rollback_is_never_allowed_without_revision_policy():
    result = engine_without_history().evaluate(proposal(action="rollback"))
    assert not result.allowed
    assert "disabled" in result.reason


def test_rollback_needs_a_known_good_image(tmp_path):
    engine = PolicyEngine(state_path=tmp_path / "policy.json")
    assert engine.evaluate(proposal(action="rollback"), rollback_available=True).allowed


def test_scale_respects_replica_ceiling():
    item = proposal(action="scale")
    item.replicas = 5
    result = engine_without_history().evaluate(item, current_replicas=2)
    assert not result.allowed


def test_scale_down_is_blocked():
    item = proposal(action="scale")
    item.replicas = 1
    result = engine_without_history().evaluate(item, current_replicas=2)
    assert not result.allowed


def test_cooldown_blocks_repeated_execution(tmp_path):
    engine = PolicyEngine(cooldown_seconds=300, state_path=tmp_path / "policy.json")
    second_process = PolicyEngine(cooldown_seconds=300, state_path=tmp_path / "policy.json")
    engine.mark_executed("demo-app")
    result = second_process.evaluate(proposal())
    assert not result.allowed
    assert "Cooldown" in result.reason


def test_circuit_breaker_opens_after_consecutive_unresolved_verifications(tmp_path):
    engine = PolicyEngine(state_path=tmp_path / "policy.json", circuit_breaker_threshold=2)
    engine.record_verification("demo-app", verified=False)
    assert engine.evaluate(proposal()).allowed

    engine.record_verification("demo-app", verified=False)
    blocked = engine.evaluate(proposal())
    assert not blocked.allowed
    assert blocked.requires_approval
    assert "Circuit breaker open" in blocked.reason
    assert engine.evaluate(proposal(), human_approved=True).allowed

    engine.record_verification("demo-app", verified=True)
    assert engine.evaluate(proposal()).allowed


def test_hourly_action_budget_requires_approval_when_exhausted(tmp_path):
    from datetime import UTC, datetime, timedelta

    state_file = tmp_path / "policy.json"
    now = datetime.now(UTC)
    recent = [(now - timedelta(minutes=20)).isoformat(), (now - timedelta(minutes=10)).isoformat()]
    state_file.write_text(
        f'{{"demo-app": {{"last_action_at": "{(now - timedelta(minutes=10)).isoformat()}", "action_history": ["{recent[0]}", "{recent[1]}"]}}}}',
        encoding="utf-8",
    )
    engine = PolicyEngine(state_path=state_file, cooldown_seconds=120, max_actions_per_hour=2)
    result = engine.evaluate(proposal())
    assert not result.allowed
    assert result.requires_approval
    assert "Hourly action budget" in result.reason
    assert engine.evaluate(proposal(), human_approved=True).allowed


def test_legacy_policy_state_format_remains_compatible(tmp_path):
    from datetime import UTC, datetime, timedelta

    state_file = tmp_path / "policy.json"
    old_ts = (datetime.now(UTC) - timedelta(seconds=30)).isoformat()
    state_file.write_text(f'{{"demo-app": "{old_ts}"}}', encoding="utf-8")
    engine = PolicyEngine(state_path=state_file, cooldown_seconds=120)
    result = engine.evaluate(proposal())
    assert not result.allowed
    assert "Cooldown" in result.reason
