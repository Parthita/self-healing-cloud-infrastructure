import pytest

from selfheal import loop, scenarios
from selfheal.policy import PolicyEngine
from selfheal.rca import diagnose


@pytest.mark.parametrize(
    ("metrics", "logs", "action"),
    [
        ({"replicas_available": 0}, [], "scale"),
        ({"cpu_cores": 0.49, "http_requests_per_second": 9}, [], "scale"),
        ({"http_5xx_per_second": 1.0}, ["ERROR: database connection pool exhausted: 20/20"], "restart"),
    ],
)
def test_fallback_rules_cover_each_failure(metrics, logs, action):
    assert diagnose({"metrics": metrics, "logs": logs}).action == action


def test_log_stream_raises_an_alert_only_for_warnings_and_errors():
    assert loop.log_signals(['2026 INFO: "GET /work" 200 OK']) == []
    assert loop.log_signals(["2026 WARNING: connections are not being returned", "2026 KeyError: 'INR'"]) == [
        "2 warning or error lines in the application logs"
    ]


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError):
        scenarios.inject("delete-everything")


def test_removing_the_state_file_clears_a_running_cooldown(tmp_path):
    engine = PolicyEngine(state_path=tmp_path / "policy.json")
    engine.mark_executed("demo-app")
    (tmp_path / "policy.json").unlink()
    engine._reload_state()
    assert engine.last_action_at == {}
