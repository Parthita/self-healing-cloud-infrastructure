"""The failure estimate is asked only before a failure and is advice only."""
from datetime import UTC, datetime, timedelta

import pytest

from selfheal import console, risk

CALM = {"http_5xx_per_second": 0.0, "replicas_available": 1.0}
ABNORMAL = {"score": 0.9, "abnormal": True}


@pytest.fixture
def asked(monkeypatch):
    states = []
    monkeypatch.setattr(risk, "DECIDER_ENABLED", True)
    monkeypatch.setattr(risk, "_asked", {"at": float("-inf")})

    class Immediate:
        def __init__(self, target, args, daemon):
            self.run = lambda: states.append(args[0])

        def start(self):
            self.run()

    monkeypatch.setattr(risk.threading, "Thread", Immediate)
    return states


def test_asked_when_flagged_and_not_more_than_once_a_minute(asked):
    assert risk.request(CALM, [], None, ABNORMAL)
    assert not risk.request(CALM, [], None, ABNORMAL)
    assert asked[0]["signals"] == ["abnormal metrics"]


@pytest.mark.parametrize(("metrics", "logs", "model"), [
    (CALM, ["INFO: ok"], None),  # Nothing flagged.
    ({**CALM, "http_5xx_per_second": 2.0}, ["ERROR: x"], ABNORMAL),  # Already failing.
    ({**CALM, "replicas_available": 0}, [], ABNORMAL),
])
def test_not_asked_without_a_flag_or_after_failure(asked, metrics, logs, model):
    assert not risk.request(metrics, logs, None, model)
    assert asked == []


def test_unanswered_call_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(risk, "LLM_API_KEY", "")
    assert risk.estimate({"signals": []})["status"] == "unavailable"


def test_console_drops_stale_or_overtaken_estimates():
    now = datetime.now(UTC)

    def event(kind, age, **details):
        return {"event_type": kind, "timestamp": (now - timedelta(seconds=age)).isoformat(), "details": details}

    estimate = event("risk_estimate", 10, status="estimated", probability=0.7)
    assert console.risk_estimate([estimate], now)["probability"] == 0.7
    assert console.risk_estimate([event("risk_estimate", 10, status="estimated", probability=0.05)], now) is None
    assert console.risk_estimate([estimate, event("execution", 5)], now) is None
    assert console.risk_estimate([estimate, event("execution", 5, dry_run=True)], now)
    assert console.risk_estimate([event("risk_estimate", 600, status="estimated", probability=0.7)], now) is None
