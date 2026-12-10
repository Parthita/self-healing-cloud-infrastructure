from selfheal import api
from selfheal.api import health, pending
from selfheal.policy import PolicyEngine


def test_control_api_health_and_pending_handlers():
    status = health()
    assert status["status"] == "ok"
    assert isinstance(pending()["incidents"], dict)


def test_cluster_free_demo_runs_rca_and_policy_and_audits(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(api, "POLICY", PolicyEngine(state_path=tmp_path / "policy.json"))
    result = api.demo_diagnose()
    assert result["proposal"]["action"] == "restart"
    assert result["policy"]["allowed"] is True
    assert result["execution"] == "not requested by demo endpoint"
    assert (tmp_path / "audit.jsonl").is_file()

