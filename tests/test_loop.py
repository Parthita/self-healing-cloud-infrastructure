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
    monkeypatch.setattr(loop, "query_prometheus", values.get)
    monkeypatch.setattr(loop, "QUERIES", {name: name for name in values})
    assert loop.observe()["http_5xx_per_second"] == 0.0


def test_pod_status_reasons_formats_oomkilled_and_image_pull():
    reasons = loop.pod_status_reasons([
        {"pod": "demo-app-1", "reason": "OOMKilled", "exit_code": 137},
        {"pod": "demo-app-2", "reason": "ImagePullBackOff", "exit_code": None},
    ])
    assert any("OOMKilled" in r and "137" in r for r in reasons)
    assert any("ImagePullBackOff" in r for r in reasons)
