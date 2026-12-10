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

