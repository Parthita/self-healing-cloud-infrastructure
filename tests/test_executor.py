import pytest

from selfheal import executor


def test_dry_run_is_side_effect_free(monkeypatch):
    monkeypatch.setattr(executor, "DRY_RUN", True)
    result = executor.execute("restart")
    assert result["dry_run"] is True
    assert result["target"] == "demo-app"


def test_executor_rejects_non_default_namespace(monkeypatch):
    monkeypatch.setattr(executor, "NAMESPACE", "kube-system")
    with pytest.raises(ValueError):
        executor.execute("restart")


@pytest.mark.parametrize("action,target,replicas", [
    ("exec", "demo-app", 2),
    ("restart", "kube-system", 2),
    ("scale", "demo-app", 5),
])
def test_executor_rejects_unsupported_or_unsafe_requests(action, target, replicas):
    with pytest.raises(ValueError):
        executor.execute(action, target, replicas)



def test_pod_statuses_extracts_oomkilled_and_crashloop(monkeypatch):
    from types import SimpleNamespace

    import kubernetes

    pods = [
        SimpleNamespace(
            metadata=SimpleNamespace(name="demo-app-abc"),
            status=SimpleNamespace(
                container_statuses=[
                    SimpleNamespace(
                        name="app",
                        restart_count=3,
                        state=SimpleNamespace(waiting=SimpleNamespace(reason="CrashLoopBackOff"), terminated=None),
                        last_state=SimpleNamespace(terminated=SimpleNamespace(reason="OOMKilled", exit_code=137)),
                    )
                ]
            ),
        ),
        SimpleNamespace(
            metadata=SimpleNamespace(name="demo-app-def"),
            status=SimpleNamespace(
                container_statuses=[
                    SimpleNamespace(
                        name="app",
                        restart_count=1,
                        state=SimpleNamespace(waiting=None, terminated=None),
                        last_state=SimpleNamespace(terminated=SimpleNamespace(reason="OOMKilled", exit_code=137)),
                    )
                ]
            ),
        ),
    ]

    class FakeCore:
        def list_namespaced_pod(self, namespace, label_selector=None, limit=None):
            return SimpleNamespace(items=pods)

    monkeypatch.setattr(kubernetes.config, "load_kube_config", lambda context=None: None)
    monkeypatch.setattr(kubernetes.client, "CoreV1Api", lambda: FakeCore())
    findings = executor.pod_statuses()
    assert len(findings) == 2
    assert findings[0]["reason"] == "CrashLoopBackOff"
    assert findings[1]["reason"] == "OOMKilled"
    assert findings[1]["exit_code"] == 137
