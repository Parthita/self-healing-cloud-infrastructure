"""The control lock covers the decision and the action, not the slow steps around them."""
import threading

import pytest

from selfheal import coordination, loop, release
from selfheal.policy import PolicyEngine
from selfheal.rca import RecoveryProposal

METRICS = {"cpu_cores": 0.1, "memory_bytes": loop.MEMORY_LIMIT, "pod_restarts": 0,
           "http_5xx_per_second": 0.0, "request_latency_p95_seconds": 0.0}
RESTART = RecoveryProposal(cause="c", evidence=["e"], confidence=0.9, action="restart",
                           target="demo-app", rationale="r")


def lock_is_free(path) -> bool:
    """Try to take the lock from another thread."""
    taken = threading.Event()

    def take():
        with coordination.control_lock(path):
            taken.set()

    threading.Thread(target=take, daemon=True).start()
    return taken.wait(timeout=2)


@pytest.fixture
def world(tmp_path, monkeypatch):
    lock = str(tmp_path / "control.lock")
    seen = {"executed": [], "free": {}}
    monkeypatch.setattr(loop, "control_lock", lambda: coordination.control_lock(lock))
    monkeypatch.setattr(loop, "PENDING_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(loop, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(loop, "POLICY", PolicyEngine(state_path=tmp_path / "state.json"))
    monkeypatch.setattr(loop, "DRY_RUN", False)
    monkeypatch.setattr(loop, "DECIDER_ENABLED", False)
    monkeypatch.setattr(loop, "_model_answers", {})
    monkeypatch.setattr(loop, "observe", lambda: dict(METRICS))
    monkeypatch.setattr(loop, "recent_logs", lambda limit: [])
    monkeypatch.setattr(loop, "memory_forecast", lambda: None)
    monkeypatch.setattr(loop, "query_prometheus", lambda query: None)
    monkeypatch.setattr(loop, "recent_release", lambda: None)
    monkeypatch.setattr(loop, "settling", lambda: False)
    monkeypatch.setattr(release, "GENERATION_PATH", tmp_path / "generation")
    monkeypatch.setattr(loop.notify, "detected", lambda *args: None)
    monkeypatch.setattr(loop.notify, "report", lambda *args: None)

    def diagnose(incident):
        seen["free"]["diagnosis"] = lock_is_free(lock)
        return RESTART

    def execute(*args, **kwargs):
        seen["free"]["execution"] = lock_is_free(lock)
        seen["executed"].append(args)
        return {"dry_run": False, "action": args[0], "target": args[1]}

    def verify(*args, **kwargs):
        seen["free"]["verification"] = lock_is_free(lock)
        return {"verified": True, "status": "healthy"}

    monkeypatch.setattr(loop, "diagnose", diagnose)
    monkeypatch.setattr(loop, "execute", execute)
    monkeypatch.setattr(loop, "verify_recovery", verify)
    return seen


def test_lock_is_held_only_while_acting(world):
    assert loop.run_once("selfheal")["verification"]["verified"]
    assert world["free"] == {"diagnosis": True, "execution": False, "verification": True}


def test_approval_also_verifies_outside_the_lock(world):
    loop._save_pending("a", RESTART.model_dump(), METRICS)
    loop.approve("a")
    assert world["free"] == {"execution": False, "verification": True}
    with pytest.raises(KeyError):
        loop.approve("a")
    assert len(world["executed"]) == 1


def test_analysis_overtaken_by_a_reset_is_discarded(world, monkeypatch):
    def diagnose(incident):
        release._new_generation()  # What a reset or a new release does.
        return RESTART

    monkeypatch.setattr(loop, "diagnose", diagnose)
    result = loop.run_once("selfheal")
    assert "changed during analysis" in result["decision"]["reason"]
    assert world["executed"] == []


def test_repeated_requests_keep_the_id_an_operator_is_looking_at(world):
    assert loop._save_pending("first", RESTART.model_dump(), METRICS) == ("first", True)
    assert loop._save_pending("second", RESTART.model_dump(), METRICS) == ("first", False)
    assert list(loop.get_pending()) == ["first"]
