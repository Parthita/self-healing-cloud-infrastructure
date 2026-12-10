from selfheal.api import health, pending


def test_control_api_health_and_pending_handlers():
    status = health()
    assert status["status"] == "ok"
    assert isinstance(pending()["incidents"], dict)

