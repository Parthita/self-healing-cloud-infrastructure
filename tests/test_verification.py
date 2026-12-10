from selfheal import verify


def test_verification_requires_independent_post_action_telemetry(monkeypatch):
    def query(text):
        if 'status=~"5.."' in text:
            return 0.0
        if "container_memory_working_set_bytes" in text:
            return 100.0
        return 1.0
    monkeypatch.setattr(verify, "query_prometheus", query)
    result = verify.verify_recovery({"http_5xx_per_second": 0.2, "memory_bytes": 200.0}, timeout_seconds=1, interval_seconds=0)
    assert result["verified"] is True
    assert result["status"] == "healthy"


def test_empty_5xx_series_counts_as_zero_during_verification(monkeypatch):
    def query(text):
        if 'status=~"5.."' in text:
            return None
        if "container_memory_working_set_bytes" in text:
            return 100.0
        return 1.0

    monkeypatch.setattr(verify, "query_prometheus", query)
    result = verify.verify_recovery({"http_5xx_per_second": 0.0, "memory_bytes": 200.0}, timeout_seconds=1, interval_seconds=0)
    assert result["verified"] is True
    assert result["http_5xx_per_second"] == 0.0


def test_high_memory_is_not_recovered_without_a_memory_reading(monkeypatch):
    def query(text):
        if "container_memory_working_set_bytes" in text:
            return None
        return 0.0 if 'status=~"5.."' in text else 1.0

    monkeypatch.setattr(verify, "query_prometheus", query)
    result = verify.verify_recovery({"memory_bytes": 250_000_000}, timeout_seconds=0.05, interval_seconds=0.01)
    assert result["verified"] is False
