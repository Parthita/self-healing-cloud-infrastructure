from selfheal.rca import diagnose


def test_high_memory_proposes_only_allowlisted_restart_with_evidence():
    proposal = diagnose({"metrics": {"memory_bytes": 250}, "memory_limit_bytes": 256})
    assert proposal.action == "restart"
    assert proposal.target == "demo-app"
    assert proposal.evidence


def test_cpu_saturation_is_diagnosed_without_unsafe_action():
    proposal = diagnose({"metrics": {"cpu_cores": 0.49}, "cpu_limit_cores": 0.5})
    assert "CPU saturation" in proposal.cause
    assert proposal.action == "none"
