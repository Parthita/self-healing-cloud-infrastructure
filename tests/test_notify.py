import json

import pytest

from selfheal import notify
from selfheal.policy import PolicyDecision
from selfheal.rca import RecoveryProposal

PROPOSAL = RecoveryProposal(
    cause="bad <users/all> release", evidence=["KeyError: 'INR'"], confidence=0.9,
    action="rollback", target="demo-app", rationale="r",
)
INCIDENT = {"incident_id": "i1", "anomaly_reasons": ["HTTP 5xx rate"]}


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(notify, "_background", lambda message, thread: messages.append((thread, json.dumps(message, ensure_ascii=False))))
    notify._sent.clear()
    return messages


def test_alert_then_report_share_one_thread_and_cannot_mention_users(sent):
    notify.detected(INCIDENT, PROPOSAL, PolicyDecision(True, False, "All policy checks passed"))
    notify.report("i1", PROPOSAL, {"dry_run": False}, {"verified": True, "http_5xx_per_second": 0.0})
    assert [thread for thread, _ in sent] == ["i1", "i1"]
    assert "Fault detected" in sent[0][1] and "Service recovered" in sent[1][1]
    assert "<users/all>" not in sent[0][1] + sent[1][1]


def test_repeated_cycles_do_not_spam_and_cooldown_is_silent(sent):
    held = PolicyDecision(False, True, "approval")
    for _ in range(3):
        notify.detected(INCIDENT, PROPOSAL, held)
    notify.detected(INCIDENT, PROPOSAL, PolicyDecision(False, False, "Cooldown period active"))
    assert len(sent) == 1


@pytest.mark.parametrize("url", ["", "https://evil.example/hook?x=1"])
def test_only_google_chat_addresses_are_used(monkeypatch, url):
    monkeypatch.setattr(notify, "GCHAT_WEBHOOK_URL", url)
    monkeypatch.setattr(notify.requests, "post", lambda *a, **k: pytest.fail("must not send"))
    assert notify.post({"text": "x"}, "t") is False


def test_evidence_lines_lose_the_container_timestamp():
    line = "2026-12-11T06:23:07.125569081Z ERROR:    database connection pool exhausted"
    assert notify._evidence_line(line) == "• ERROR: database connection pool exhausted"
