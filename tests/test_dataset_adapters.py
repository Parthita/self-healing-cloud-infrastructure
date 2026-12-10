import json
import zipfile

from selfheal.dataset import prepare_aiopsarena_case, prepare_gaia_metric_detection


def test_aiopsarena_adapter_uses_groundtruth_intervals(tmp_path):
    archive = tmp_path / "case.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("Case-1/groundtruth/groundtruth.json", json.dumps({
            "timestamp": [100], "failure_type": ["cpu"], "duration": [15],
        }))
        bundle.writestr(
            "Case-1/metric/container/kpi_cpu.csv",
            "timestamp,cmdb_id,kpi_name,value\n90,pod-a,cpu,1\n100,pod-a,cpu,2\n115,pod-a,cpu,3\n",
        )
    output = tmp_path / "out.csv"
    report = prepare_aiopsarena_case(str(archive), str(output))
    assert report["rows"] == 3
    assert report["label_counts"] == {"normal": 2, "cpu": 1}


def test_gaia_adapter_preserves_series_and_point_labels(tmp_path):
    archive = tmp_path / "gaia.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("metric_detection/linear/a.csv", "timestamp,value,label\n0,1,0\n300000,2,1\n")
        bundle.writestr("metric_detection/periodic/b.csv", "timestamp,value,label\n0,5,0\n300000,4,0\n")
    output = tmp_path / "gaia.csv"
    result = prepare_gaia_metric_detection(str(archive), str(output))
    assert result["series"] == 2
    assert result["rows"] == 4
    assert result["label_counts"] == {"normal": 3, "anomaly": 1}

