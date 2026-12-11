"""The console's own requests: build and deploy, fault injection, reset and save policy."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from selfheal import api, console, org_policy, release

ROOT = Path(__file__).resolve().parents[1]
# What app.js sends: its own header plus the token from the operator field.
HEADERS = {"X-Selfheal": "1", "X-Admin-Token": "test-admin-token"}
UPLOAD = {"filename": "v1_working.py", "code": (ROOT / "demo" / "releases" / "v1_working.py").read_text(encoding="utf-8")}


@pytest.fixture
def client():
    return TestClient(api.app)


@pytest.fixture
def build(tmp_path, monkeypatch):
    """Run the real release code with Docker, kind and the cluster replaced."""
    calls = {"commands": [], "images": []}
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "demo-app").mkdir()
    (tmp_path / "demo-app" / "Dockerfile").write_text("FROM scratch\n")
    for name in ("STATE_PATH", "QUIET_PATH", "GENERATION_PATH"):
        monkeypatch.setattr(release, name, tmp_path / name.lower())
    monkeypatch.setattr(release, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(release, "_run", lambda *command: calls["commands"].append(command))
    monkeypatch.setattr(release, "current_image", lambda: "selfheal-demo:0.1")
    monkeypatch.setattr(release, "_service_is_healthy", lambda: True)
    monkeypatch.setattr(release, "set_image", calls["images"].append)
    return calls


@pytest.mark.parametrize(("path", "body"), [
    ("/api/release", UPLOAD), ("/api/scenarios/pods-down", None), ("/api/reset", None),
])
def test_mutating_controls_need_the_administrator_token(client, build, monkeypatch, path, body):
    monkeypatch.setattr(console.scenarios, "inject", lambda name: pytest.fail("must not inject"))
    monkeypatch.setattr(release, "reset", lambda: pytest.fail("must not reset"))
    assert client.post(path, json=body, headers={"X-Selfheal": "1"}).status_code == 401
    assert client.post(path, json=body, headers={**HEADERS, "X-Admin-Token": "wrong"}).status_code == 401
    assert client.post(path, json=body, headers={"X-Admin-Token": "test-admin-token"}).status_code == 403
    assert build["commands"] == []


def test_controls_stay_closed_when_no_token_is_configured(client, monkeypatch):
    monkeypatch.setattr(console, "POLICY_ADMIN_TOKEN", "")
    assert client.post("/api/reset", headers=HEADERS).status_code == 403


def test_upload_builds_loads_and_deploys(client, build):
    response = client.post("/api/release", json=UPLOAD, headers=HEADERS)
    assert response.status_code == 200
    deployed = response.json()
    assert deployed["known_good_image"] == "selfheal-demo:0.1"
    assert build["images"] == [deployed["current_image"]]
    assert [command[1] for command in build["commands"]] == ["build", "load"]
    assert release.read_state()["filename"] == "v1_working.py"


def test_upload_with_a_syntax_error_builds_nothing(client, build):
    response = client.post("/api/release", json={"filename": "x.py", "code": "def ("}, headers=HEADERS)
    assert response.status_code == 400 and "Syntax error" in response.json()["detail"]
    assert build["commands"] == [] and build["images"] == []


def test_save_policy_round_trip(client, tmp_path, monkeypatch):
    monkeypatch.setenv("ORG_POLICY_PATH", str(tmp_path / "org.json"))
    monkeypatch.setattr(console, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    shown = client.get("/api/policy").json()
    assert shown["editable"]
    changed = {**shown["policy"], "actions": {"restart": "approval", "scale": "automatic", "rollback": "blocked"},
               "max_replicas": 3}
    saved = client.put("/api/policy", json={"policy": changed, "changed_by": "ops"}, headers=HEADERS)
    assert saved.status_code == 200
    assert client.get("/api/policy").json()["policy"] == changed
    assert org_policy.load().actions.rollback == "blocked"
    assert "policy_changed" in (tmp_path / "audit.jsonl").read_text()


def test_page_sends_the_token_with_every_mutating_request():
    script = (console.WEB / "app.js").read_text(encoding="utf-8")
    page = (console.WEB / "index.html").read_text(encoding="utf-8")
    assert 'id="admin-token"' in page
    for line in script.splitlines():
        if 'method: "POST"' in line or 'method: "PUT"' in line:
            assert "token" in line, line


def test_synthetic_diagnosis_cannot_be_triggered_cross_site(client):
    assert client.post("/demo/diagnose").status_code == 403
