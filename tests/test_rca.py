from selfheal import rca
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


def test_llm_proposal_is_schema_validated_and_cannot_change_allowlisted_target(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            import json
            return {"choices": [{"message": {"content": json.dumps({
                "cause": "Memory pressure",
                "evidence": ["memory_bytes=250"],
                "confidence": 0.9,
                "action": "restart",
                "target": "demo-app",
                "rationale": "Restart the unhealthy demo process and verify recovery.",
                "replicas": 2,
            })}}]}

    monkeypatch.setattr(rca, "LLM_ENABLED", True)
    monkeypatch.setattr(rca, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(rca, "requests", type("Requests", (), {"post": lambda *args, **kwargs: Response()}))
    proposal = diagnose({"metrics": {"memory_bytes": 250}, "memory_limit_bytes": 256})
    assert proposal.diagnosis_source == "llm"
    assert proposal.action == "restart"
    assert proposal.target == "demo-app"


def test_llm_failure_falls_back_to_rules_without_raising(monkeypatch):
    monkeypatch.setattr(rca, "LLM_ENABLED", True)
    monkeypatch.setattr(rca, "LLM_API_KEY", "test-key")

    def fail(*args, **kwargs):
        raise rca.requests.Timeout("unavailable")

    monkeypatch.setattr(rca.requests, "post", fail)
    proposal = diagnose({"metrics": {"memory_bytes": 250}, "memory_limit_bytes": 256})
    assert proposal.diagnosis_source == "rules"
    assert "LLM unavailable" in proposal.rationale


def test_llm_hallucinated_evidence_is_rejected(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            import json
            proposal = {
                "cause": "Memory pressure",
                "evidence": ["the pod is OOMKilled"],
                "confidence": 0.9,
                "action": "restart",
                "target": "demo-app",
                "rationale": "Restart the demo process.",
                "replicas": 2,
            }
            return {"choices": [{"message": {"content": json.dumps(proposal)}}]}

    monkeypatch.setattr(rca, "LLM_ENABLED", True)
    monkeypatch.setattr(rca, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(rca.requests, "post", lambda *args, **kwargs: Response())
    proposal = diagnose({"metrics": {"memory_bytes": 250}, "memory_limit_bytes": 256})
    assert proposal.diagnosis_source == "rules"
    assert "deterministic fallback used" in proposal.rationale


def test_errors_after_a_release_propose_rollback_with_the_error_line():
    error = '2026-01-01T00:00:00Z KeyError: \'INR\''
    proposal = diagnose({
        "metrics": {"http_5xx_per_second": 1.5},
        "recent_release": {"image": "selfheal-demo:rel-2", "previous_image": "selfheal-demo:0.1", "seconds_ago": 30},
        "logs": [error],
    })
    assert proposal.action == "rollback"
    assert error in proposal.evidence


def test_rules_handle_oomkilled_and_image_pull_backoff():
    oom = diagnose({
        "metrics": {"pod_restarts": 1},
        "pod_statuses": [{"pod": "demo-app-1", "reason": "OOMKilled", "exit_code": 137}],
    })
    assert oom.action == "restart"
    assert "pod_status=OOMKilled" in oom.evidence

    pull = diagnose({
        "metrics": {"http_5xx_per_second": 0.0},
        "recent_release": {"image": "selfheal-demo:rel-bad", "previous_image": "selfheal-demo:0.1", "seconds_ago": 20},
        "pod_statuses": [{"pod": "demo-app-2", "reason": "ImagePullBackOff", "exit_code": None}],
    })
    assert pull.action == "rollback"
    assert "pod_status=ImagePullBackOff" in pull.evidence
