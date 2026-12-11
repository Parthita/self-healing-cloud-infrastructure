"""The trained model flags abnormal metrics and never causes an action."""
from datetime import UTC, datetime, timedelta

from selfheal import anomaly, console, loop

NORMAL = {"cpu_cores": 0.005, "memory_bytes": 37 * 1048576, "http_requests_per_second": 2.5,
          "request_latency_p95_seconds": 0.005, "http_5xx_per_second": 0.0}


def series(latest: dict, samples: int = 100, now: float = 10_000.0) -> dict:
    return {name: {now - 5 * i: (latest[name] if i == 0 else value) for i in range(samples)}
            for name, value in NORMAL.items()}


def test_leak_and_surge_are_abnormal_and_a_quiet_service_is_not():
    assert not anomaly.assess(series(NORMAL), 10_000.0)["abnormal"]
    assert anomaly.assess(series({**NORMAL, "memory_bytes": 200 * 1048576}), 10_000.0)["abnormal"]
    surge = {**NORMAL, "cpu_cores": 0.45, "http_requests_per_second": 7.0, "request_latency_p95_seconds": 0.4}
    assert anomaly.assess(series(surge), 10_000.0)["abnormal"]


def test_no_opinion_without_enough_history():
    assert anomaly.assess(series(NORMAL, samples=20), 10_000.0) is None


def test_warning_alone_never_diagnoses_or_acts(monkeypatch):
    events = []
    monkeypatch.setattr(loop, "live_assessment", lambda: {"score": 0.9, "abnormal": True})
    monkeypatch.setattr(loop, "_model_warned", {"active": False})
    monkeypatch.setattr(loop, "observe", lambda: {**NORMAL, "pod_restarts": 0, "replicas_available": 1.0})
    monkeypatch.setattr(loop, "recent_logs", lambda limit: [])
    monkeypatch.setattr(loop, "memory_forecast", lambda: None)
    monkeypatch.setattr(loop, "record", lambda kind, details, path: events.append(kind))
    def forbidden(*args, **kwargs):
        raise AssertionError("a model warning must not lead here")

    for name in ("diagnose", "execute"):
        monkeypatch.setattr(loop, name, forbidden)
    for _ in range(2):
        result = loop._run_once("selfheal")
    assert result["healthy"] and result["model"]["abnormal"]
    assert events.count("model_warning") == 1 and "incident_detected" not in events


def test_console_shows_only_a_current_warning():
    now = datetime.now(UTC)

    def observed(age, abnormal):
        return {"event_type": "telemetry_observed", "timestamp": (now - timedelta(seconds=age)).isoformat(),
                "details": {"model": {"score": 0.9, "abnormal": abnormal}}}

    assert console.model_warning([observed(5, True)], now)
    assert console.model_warning([observed(5, True), observed(1, False)], now) is None
    assert console.model_warning([observed(300, True)], now) is None
