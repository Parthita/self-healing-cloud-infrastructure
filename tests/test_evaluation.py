import pandas as pd

from selfheal.evaluation import _metrics, _split_groups


def test_false_alarm_rate_uses_observed_sampling_frequency():
    result = _metrics([0, 0, 1, 0], [1.0, 0.0, 1.0, 1.0], 0.5, sampling_seconds=15)
    assert result["false_alarms_per_hour"] == 160.0


def test_single_run_uses_purged_chronological_split():
    frame = pd.DataFrame({"timestamp": range(100)})
    labels = pd.Series([0] * 50 + [1] * 30 + [0] * 20)
    groups = pd.Series(["one-run"] * 100)
    train, test, mode = _split_groups(frame, labels, groups, purge=12)
    assert mode == "chronological_within_case_purged"
    assert max(train) < min(test)
    assert min(test) - max(train) > 1

