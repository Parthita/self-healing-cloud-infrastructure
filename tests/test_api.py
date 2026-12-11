from selfheal import api
from selfheal.api import health
from selfheal.policy import PolicyEngine


def test_control_api_health_handler():
    status = health()
    assert status["status"] == "ok"


def test_cluster_free_demo_runs_rca_and_policy_and_audits(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(api, "POLICY", PolicyEngine(state_path=tmp_path / "policy.json"))
    result = api.demo_diagnose()
    assert result["proposal"]["action"] == "restart"
    assert result["policy"]["allowed"] is True
    assert result["execution"] == "not requested by demo endpoint"
    assert (tmp_path / "audit.jsonl").is_file()



def test_swagger_docs_and_openapi_schema_are_served():
    from fastapi.testclient import TestClient

    client = TestClient(api.app)
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "Swagger UI" in docs.text

    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    body = spec.json()
    assert body["info"]["title"] == "Self-Heal Control API"
    assert "/health" in body["paths"]
    assert "/api/policy" in body["paths"]
    schemes = body["components"]["securitySchemes"]
    assert "APIKeyHeader" in schemes or any("X-Admin-Token" in str(v) for v in schemes.values())
