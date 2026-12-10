import json

import pandas as pd
import pytest

from selfheal.experiment import apply_ground_truth_labels


def test_labels_samples_only_inside_recorded_fault_window(tmp_path):
    telemetry = tmp_path / "telemetry.csv"
    truth = tmp_path / "ground_truth.jsonl"
    output = tmp_path / "labeled.csv"
    pd.DataFrame(
        {
            "timestamp": [
                "2025-01-01T00:00:00Z",
                "2025-01-01T00:00:10Z",
                "2025-01-01T00:00:20Z",
                "2025-01-01T00:00:30Z",
            ],
            "experiment_id": ["trial-1"] * 4,
            "memory_bytes": [1, 2, 3, 4],
        }
    ).to_csv(telemetry, index=False)
    truth.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "experiment_id": "trial-1",
                        "fault_label": "memory-leak",
                        "start_time": "2025-01-01T00:00:10Z",
                    }
                ),
                json.dumps(
                    {
                        "experiment_id": "trial-1",
                        "end_time": "2025-01-01T00:00:20Z",
                        "status": "completed",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    result = apply_ground_truth_labels(str(telemetry), str(truth), str(output), "trial-1")

    labels = pd.read_csv(output)["fault_label"].tolist()
    assert labels == ["normal", "memory-leak", "memory-leak", "normal"]
    assert result["fault_samples"] == 2


def test_labeling_rejects_incomplete_ground_truth(tmp_path):
    telemetry = tmp_path / "telemetry.csv"
    truth = tmp_path / "ground_truth.jsonl"
    pd.DataFrame(
        {"timestamp": ["2025-01-01T00:00:10Z"], "experiment_id": ["trial-1"]}
    ).to_csv(telemetry, index=False)
    truth.write_text(
        json.dumps(
            {
                "experiment_id": "trial-1",
                "fault_label": "memory-leak",
                "start_time": "2025-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="one start and one end"):
        apply_ground_truth_labels(str(telemetry), str(truth), str(tmp_path / "out.csv"), "trial-1")
