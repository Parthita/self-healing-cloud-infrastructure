import pytest

from selfheal import decider
from selfheal.rca import RecoveryProposal

PROPOSAL = RecoveryProposal(
    cause="bad release", evidence=["e"], confidence=0.9,
    action="rollback", target="demo-app", rationale="r",
)


def answer(monkeypatch, payload):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return payload

    monkeypatch.setattr(decider, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(decider.requests, "post", lambda *args, **kwargs: Response())


@pytest.mark.parametrize(("probability", "status"), [(0.93, "agrees"), (0.1, "doubts")])
def test_probability_decides_agreement(monkeypatch, probability, status):
    answer(monkeypatch, {"answers": {"justified": {"type": "noul", "noul": probability}}})
    assert decider.review({}, PROPOSAL)["status"] == status


def test_refusal_or_unexpected_reply_is_unavailable(monkeypatch):
    answer(monkeypatch, {"answers": {"justified": {"type": "refusal"}}})
    assert decider.review({}, PROPOSAL)["status"] == "unavailable"
