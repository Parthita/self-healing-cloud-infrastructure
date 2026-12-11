import pandas as pd

from selfheal.dataset import label_future_failures
from selfheal.features import build_features


def test_future_labels_do_not_cross_experiment_boundary():
    frame = pd.DataFrame({
        "fault_label": ["normal", "normal", "normal", "memory"],
        "experiment_id": ["a", "a", "b", "b"],
    })
    labels = label_future_failures(frame, horizon_samples=2)
    assert labels.fillna(-1).tolist() == [0, 0, 1, -1]


def test_samples_inside_a_fault_are_masked_not_positive():
    frame = pd.DataFrame({"fault_label": ["normal", "normal", "memory", "memory", "memory", "normal"]})
    labels = label_future_failures(frame, horizon_samples=1)
    assert labels.fillna(-1).tolist() == [0, 1, -1, -1, -1, 0]


def test_feature_history_resets_per_experiment():
    frame = pd.DataFrame({"cpu_cores": [10.0, 0.0], "experiment_id": ["a", "b"]})
    output = build_features(frame, window=3)
    assert output.loc[1, "cpu_cores_mean"] == 0
    assert output.loc[1, "cpu_cores_max"] == 0


def test_feature_builder_handles_missing_values_and_extra_numeric_metrics():
    frame = pd.DataFrame({"timestamp": [1, 2, 3], "metric_a": [1.0, None, 3.0], "fault_label": ["normal"] * 3})
    output = build_features(frame)
    assert "metric_a_mean" in output
    assert output.notna().all().all()

