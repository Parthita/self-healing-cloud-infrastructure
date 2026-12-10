from selfheal import loop


def test_observe_treats_empty_error_series_as_zero(monkeypatch):
    values = {
        "cpu_cores": 0.1,
        "memory_bytes": 100,
        "pod_restarts": 0,
        "http_requests_per_second": 0.0,
        "http_5xx_per_second": None,
        "request_latency_p95_seconds": None,
    }
    monkeypatch.setattr(loop, "query_prometheus", lambda query: values[query])
    monkeypatch.setattr(loop, "QUERIES", {name: name for name in values})
    assert loop.observe()["http_5xx_per_second"] == 0.0
