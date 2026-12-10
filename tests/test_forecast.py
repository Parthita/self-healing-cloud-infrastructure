import pytest

from selfheal.forecast import estimate
from selfheal.rca import diagnose

MB = 1024 * 1024
THRESHOLD = 217 * MB


def series(levels_mb):
    return [(index * 10.0, value * MB) for index, value in enumerate(levels_mb)]


def test_steady_rise_gives_time_to_threshold():
    trend = estimate(series([40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150]), THRESHOLD)
    assert trend == {"seconds_to_threshold": 70, "growth_mb_per_second": 1.0}


@pytest.mark.parametrize(
    "levels",
    [
        [40] * 12,  # flat
        [40] * 8 + [200] * 4,  # one sudden jump
        [150, 140, 120, 100, 90, 70, 60, 50],  # falling
        [40, 90, 40, 90, 40, 90, 40, 90],  # noisy
        [100, 200],  # too little data
    ],
)
def test_no_forecast_without_a_clear_rising_trend(levels):
    assert estimate(series(levels), THRESHOLD) is None


@pytest.mark.parametrize(("seconds", "action"), [(200, "none"), (50, "restart")])
def test_rules_warn_first_and_act_only_when_close(seconds, action):
    trend = {"seconds_to_threshold": seconds, "growth_mb_per_second": 1.0}
    assert diagnose({"metrics": {}, "memory_forecast": trend}).action == action
