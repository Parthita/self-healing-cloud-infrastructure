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


@pytest.mark.parametrize(
    ("memory", "expected"),
    [
        # Effect appears after the injector stops and never clears.
        ([40, 40, 40, 140, 250, 250], "NFFFFF"),
        # Effect clears: three healthy samples end the label.
        ([40, 40, 250, 250, 40, 40, 40], "NFFFNNN"),
        # Never unhealthy: only the injection interval is labeled.
        ([40, 40, 40, 140, 40, 40], "NFNNNN"),
    ],
)
def test_label_follows_the_fault_effect(tmp_path, memory, expected):
    telemetry = tmp_path / "telemetry.csv"
    truth = tmp_path / "ground_truth.jsonl"
    stamps = [f"2025-01-01T00:00:{index * 5:02d}Z" for index in range(len(memory))]
    pd.DataFrame(
        {
            "timestamp": stamps,
            "experiment_id": "trial-1",
            "cpu_cores": 0.01,
            "memory_bytes": [value * 1_000_000 for value in memory],
            "http_requests_per_second": 0.5,
        }
    ).to_csv(telemetry, index=False)
    truth.write_text(
        json.dumps({"experiment_id": "trial-1", "fault_label": "memory-leak", "start_time": stamps[1]})
        + chr(10)
        + json.dumps({"experiment_id": "trial-1", "end_time": "2025-01-01T00:00:07Z", "status": "completed"}),
        encoding="utf-8",
    )

    apply_ground_truth_labels(str(telemetry), str(truth), str(telemetry), "trial-1")

    labels = pd.read_csv(telemetry)["fault_label"]
    assert "".join("N" if label == "normal" else "F" for label in labels) == expected
