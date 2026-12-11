from types import SimpleNamespace

import pytest

from selfheal import executor, loop, release, scaling
from selfheal.org_policy import ActionModes, OrgPolicy, save
from selfheal.policy import PolicyEngine
from selfheal.rca import RecoveryProposal


def down(replicas=1):
    return RecoveryProposal(cause="c", evidence=["e"], confidence=0.9, action="scale",
                            target="demo-app", rationale="r", replicas=replicas)


def engine(tmp_path):
    return PolicyEngine(state_path=tmp_path / "state.json")


def test_policy_removes_pods_only_when_idleness_was_measured(tmp_path):
    assert engine(tmp_path).evaluate(down(), current_replicas=3, sustained_idle=True).allowed
    assert not engine(tmp_path).evaluate(down(), current_replicas=3).allowed
    assert not engine(tmp_path).evaluate(down(2), current_replicas=3, sustained_idle=True).allowed
    assert not engine(tmp_path).evaluate(down(), current_replicas=1, sustained_idle=True).allowed


def test_scale_down_waits_longer_than_other_actions(tmp_path):
    from datetime import UTC, datetime, timedelta

    policy = engine(tmp_path)
    (tmp_path / "state.json").write_text(
        f'{{"demo-app": "{(datetime.now(UTC) - timedelta(seconds=200)).isoformat()}"}}')
    assert policy.evaluate(down(4), current_replicas=3).allowed
    assert "Cooldown" in policy.evaluate(down(), current_replicas=3, sustained_idle=True).reason


@pytest.mark.parametrize(("values", "idle"), [
    ((0.05, 2.0, 20), True),
    ((0.40, 2.0, 20), False),  # Busy processor.
    ((0.05, 7.0, 20), False),  # Busy traffic.
    ((0.05, 2.0, 5), False),   # Not idle for long enough.
    ((None, 2.0, 20), False),  # Missing data is never idleness.
])
def test_low_load_must_be_sustained(monkeypatch, values, idle):
    answers = dict(zip((scaling.CPU_PEAK, scaling.TRAFFIC_PEAK, scaling.SCALED_SAMPLES), values))
    monkeypatch.setattr(scaling, "query_prometheus", answers.get)
    assert (scaling.sustained_low_load() is not None) is idle


def fake_cluster(monkeypatch, replicas):
    patched = []
    api = SimpleNamespace(
        read_namespaced_deployment=lambda *a: SimpleNamespace(spec=SimpleNamespace(replicas=replicas)),
        patch_namespaced_deployment_scale=lambda name, ns, body: patched.append(body),
    )
    monkeypatch.setattr(executor, "apps_api", lambda: api)
    monkeypatch.setattr(executor, "DRY_RUN", False)
    return patched


def test_executor_scales_down_only_to_one_and_only_when_told(monkeypatch):
    patched = fake_cluster(monkeypatch, 3)
    for kwargs in ({"replicas": 1}, {"replicas": 2, "scale_down": True}):
        with pytest.raises(ValueError):
            executor.execute("scale", **kwargs)
    assert executor.execute("scale", replicas=1, scale_down=True)["scale_down"]
    assert patched == [{"spec": {"replicas": 1}}]


@pytest.fixture
def idle_cluster(tmp_path, monkeypatch):
    done = []
    metrics = {"cpu_cores": 0.02, "memory_bytes": 1.0, "pod_restarts": 0, "http_5xx_per_second": 0.0,
               "request_latency_p95_seconds": 0.0, "replicas_available": 3.0}
    monkeypatch.setenv("ORG_POLICY_PATH", str(tmp_path / "org.json"))
    monkeypatch.setattr(loop, "PENDING_PATH", str(tmp_path / "pending.json"))
    monkeypatch.setattr(loop, "AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr(loop, "POLICY", engine(tmp_path))
    monkeypatch.setattr(release, "GENERATION_PATH", tmp_path / "generation")
    monkeypatch.setattr(loop, "settling", lambda: False)
    monkeypatch.setattr(loop, "observe", lambda: dict(metrics))
    monkeypatch.setattr(loop, "recent_logs", lambda limit: [])
    monkeypatch.setattr(loop, "memory_forecast", lambda: None)
    monkeypatch.setattr(loop, "recent_release", lambda: None)
    monkeypatch.setattr(loop, "current_replicas", lambda: 3)
    monkeypatch.setattr(loop, "sustained_low_load", lambda: ["peak_total_cpu_cores_5m=0.020"])
    monkeypatch.setattr(loop, "DRY_RUN", True)
    monkeypatch.setattr(loop, "execute", lambda *a, **k: done.append((a, k)) or {"dry_run": True, "action": "scale"})
    return done


def test_healthy_idle_service_returns_to_one_pod(idle_cluster):
    result = loop.run_once("selfheal")
    assert result["healthy"] and result["scale_down"]["execution"]["action"] == "scale"
    assert idle_cluster == [(("scale", "demo-app", 1), {"scale_down": True})]


def test_baseline_mode_never_scales_down(idle_cluster):
    assert "scale_down" not in loop.run_once("reactive")
    assert idle_cluster == []


def test_scale_down_respects_the_organisation_gate(idle_cluster):
    save(OrgPolicy(actions=ActionModes(scale="approval")))
    first = loop.run_once("selfheal")["scale_down"]
    second = loop.run_once("selfheal")["scale_down"]
    assert first["approval_required"] and first["incident_id"] == second["incident_id"]
    assert idle_cluster == []
    loop.approve(first["incident_id"])
    assert len(idle_cluster) == 1
