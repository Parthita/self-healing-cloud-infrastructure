from selfheal.policy import PolicyEngine
from selfheal.rca import RecoveryProposal

def proposal(confidence=0.9, action="restart", target="demo-app"):
    return RecoveryProposal(
        cause="test", evidence=["test signal"], confidence=confidence,
        action=action, target=target, rationale="test",
    )

def test_high_confidence_allowlisted_action_passes():
    result = PolicyEngine().evaluate(proposal())
    assert result.allowed

def test_low_confidence_requires_approval():
    result = PolicyEngine().evaluate(proposal(confidence=0.2))
    assert not result.allowed
    assert result.requires_approval

def test_unknown_target_is_rejected():
    result = PolicyEngine().evaluate(proposal(target="kube-system"))
    assert not result.allowed
