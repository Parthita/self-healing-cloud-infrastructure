import pandas as pd
import pytest

from selfheal import loop
from selfheal.trial_report import analyze_trial, summarize

LOW, HIGH = 40_000_000, 250_000_000


def at(second: int) -> str:
    return f"2026-01-01T00:{second // 60:02d}:{second % 60:02d}+00:00"


def telemetry(memory: list[float]) -> pd.DataFrame:
    return pd.DataFrame([
        {"timestamp": at(index * 5), "experiment_id": "t1", "cpu_cores": 0.01,
         "memory_bytes": value, "http_requests_per_second": 0.5,
         "http_5xx_per_second": None, "request_latency_p95_seconds": 0.01}
        for index, value in enumerate(memory)
    ])


TRUTH = [
    {"experiment_id": "t1", "fault_label": "memory-leak", "start_time": at(10)},
    {"experiment_id": "t1", "end_time": at(20), "status": "completed"},
]


def audit(mode: str, alerts: list[int]) -> list[dict]:
    events = [
        {"timestamp": at(second), "event_type": "telemetry_observed", "details": {"mode": mode, "dry_run": False}}
        for second in (0, 5)
    ]
    events += [
        {"timestamp": at(second), "event_type": "incident_detected", "details": {"observed_at": at(second)}}
        for second in alerts
    ]
    return events


def test_measures_detection_and_recovery_from_telemetry():
    frame = telemetry([LOW, LOW, LOW, HIGH, HIGH, LOW, LOW, LOW])
    result = analyze_trial(frame, TRUTH, audit("selfheal", [17]))
    assert result["time_to_detect_seconds"] == 7
    assert result["time_to_recover_seconds"] == 8
    assert result["pre_fault_alerts"] == 0


def test_unrecovered_baseline_lowers_success_rate_without_a_recovery_time():
    frame = telemetry([LOW, LOW, LOW, HIGH, HIGH, HIGH])
    row = summarize([analyze_trial(frame, TRUTH, audit("reactive", [17]))])[0]
    assert row["recovery_success_rate"] == 0
    assert row["mean_time_to_recover_seconds"] is None


def test_missing_memory_is_not_recovery():
    frame = telemetry([LOW, LOW, LOW, HIGH, None, None, None])
    assert analyze_trial(frame, TRUTH, audit("selfheal", [17]))["recovered"] is False


@pytest.mark.parametrize(
    ("frame", "events"),
    [
        (telemetry([HIGH, HIGH, LOW]), audit("reactive", [])),
        (telemetry([LOW, LOW, HIGH]), []),
        (telemetry([LOW, LOW, HIGH]), audit("reactive", []) + audit("selfheal", [])),
    ],
)
def test_excludes_contaminated_or_unmonitored_trials(frame, events):
    assert "excluded" in analyze_trial(frame, TRUTH, events)


def test_reactive_mode_alerts_without_diagnosing_or_acting(monkeypatch):
    metrics = {"cpu_cores": 0.1, "memory_bytes": HIGH, "pod_restarts": 0,
               "http_5xx_per_second": 0.0, "request_latency_p95_seconds": 0.0}
    events = []

    def forbidden(*args, **kwargs):
        raise AssertionError("the baseline must not predict, diagnose or act")

    monkeypatch.setattr(loop, "observe", lambda: metrics)
    monkeypatch.setattr(loop, "record", lambda kind, details, path: events.append(kind))
    for name in ("memory_forecast", "live_assessment", "diagnose", "execute", "recent_logs"):
        monkeypatch.setattr(loop, name, forbidden)
    result = loop._run_once("reactive")
    assert result["healthy"] is False
    assert events == ["telemetry_observed", "incident_detected"]
