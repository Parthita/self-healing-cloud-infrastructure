import pytest
from fastapi.testclient import TestClient

from selfheal import api, console
from selfheal.org_policy import ActionModes, OrgPolicy, save
from selfheal.policy import PolicyEngine
from selfheal.rca import RecoveryProposal

RESTART = RecoveryProposal(
    cause="c", evidence=["e"], confidence=0.9, action="restart", target="demo-app", rationale="r",
)
HEADERS = {"X-Admin-Token": "test-admin-token"}


@pytest.fixture
def policy_file(tmp_path, monkeypatch):
    path = tmp_path / "org.json"
    monkeypatch.setenv("ORG_POLICY_PATH", str(path))
    monkeypatch.setattr(console, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    return path


def engine(tmp_path):
    return PolicyEngine(state_path=tmp_path / "state.json")


@pytest.mark.parametrize(("mode", "allowed", "approval"), [("approval", False, True), ("blocked", False, False)])
def test_organisation_mode_is_enforced(tmp_path, policy_file, mode, allowed, approval):
    save(OrgPolicy(actions=ActionModes(restart=mode)))
    decision = engine(tmp_path).evaluate(RESTART)
    assert (decision.allowed, decision.requires_approval) == (allowed, approval)


def test_blocked_action_cannot_be_approved(tmp_path, policy_file):
    save(OrgPolicy(actions=ActionModes(restart="blocked")))
    assert not engine(tmp_path).evaluate(RESTART, human_approved=True).allowed


def test_unreadable_policy_fails_closed(tmp_path, policy_file):
    policy_file.write_text("{not json")
    assert engine(tmp_path).evaluate(RESTART).requires_approval


def test_api_changes_policy_only_with_the_token_and_within_hard_limits(tmp_path, policy_file):
    client = TestClient(api.app)
    body = {"changed_by": "ops lead", "policy": {"min_confidence": 0.95}}
    assert client.put("/api/policy", json=body).status_code == 401
    weaker = {"changed_by": "x", "policy": {"min_confidence": 0.1, "cooldown_seconds": 1}}
    assert client.put("/api/policy", json=weaker, headers=HEADERS).status_code == 422
    assert client.put("/api/policy", json=body, headers=HEADERS).status_code == 200
    assert engine(tmp_path).evaluate(RESTART).requires_approval


def test_demo_controls_refuse_cross_site_style_requests():
    client = TestClient(api.app)
    assert client.post("/api/reset").status_code == 403
    assert client.get("/api/policy", headers={"host": "evil.example"}).status_code == 400


def test_story_follows_the_incident_that_was_acted_on():
    def event(kind, **details):
        return {"event_type": kind, "timestamp": "2026-01-01T00:00:00+00:00", "details": details}

    result = console.story([
        event("fault_injected", scenario="stuck-pool"),
        event("incident_detected", incident_id="a"),
        event("diagnosis", incident_id="a", action="none"),
        event("incident_detected", incident_id="b"),
        event("diagnosis", incident_id="b", action="restart"),
        event("execution", incident_id="b"),
    ])
    assert result["stages"]["diagnosis"]["details"]["action"] == "restart"
    assert result["early_warning"]["details"]["incident_id"] == "a"
