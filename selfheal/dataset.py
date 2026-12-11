from __future__ import annotations

import pandas as pd


def label_future_failures(
    frame: pd.DataFrame, horizon_samples: int = 12, group_column: str = "experiment_id"
) -> pd.Series:
    """Label whether a fault begins in the next horizon, without crossing run boundaries.

    Labels describe the *future* of each row. Samples already inside a fault are
    returned as missing, so a predictor neither trains nor is scored on them; they
    belong to anomaly detection instead.
    """
    if horizon_samples < 1:
        raise ValueError("horizon_samples must be positive")
    if "fault_label" not in frame:
        raise ValueError("frame must include fault_label")
    fault = frame["fault_label"].fillna("normal").ne("normal").astype("int8")
    groups = frame[group_column].fillna("single-run") if group_column in frame else pd.Series("single-run", index=frame.index)
    target = pd.Series(0, index=frame.index, dtype="Int8")
    for indexes in groups.groupby(groups, sort=False).groups.values():
        future = pd.concat([fault.loc[indexes].shift(-step) for step in range(1, horizon_samples + 1)], axis=1)
        target.loc[indexes] = future.max(axis=1).fillna(0).astype("int8")
    return target.mask(fault.eq(1))


def prepare_aiopsarena_metrics(source_dir: str, output_path: str, max_files: int | None = None) -> dict:
    """Convert AIOpsArena long-form metric CSV files to timestamped wide rows.

    This keeps the original metric names as columns and does not invent labels.
    Fault intervals are a separate annotation input and are joined only when present.
    """
    from pathlib import Path

    root = Path(source_dir)
    files = sorted(root.rglob("*.csv"))
    files = [p for p in files if any(parent in {"metric", "metrics"} for parent in p.parts)]
    if max_files:
        files = files[:max_files]
    if not files:
        raise FileNotFoundError(f"No metric CSV files found below {root}")
    frames = []
    for path in files:
        frame = pd.read_csv(path)
        required = {"timestamp", "cmdb_id", "kpi_name", "value"}
        if not required.issubset(frame.columns):
            continue
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frames.append(frame.dropna(subset=["timestamp", "value"]))
    if not frames:
        raise ValueError("No files matched AIOpsArena metric schema (timestamp, cmdb_id, kpi_name, value)")
    long = pd.concat(frames, ignore_index=True)
    long["timestamp"] = pd.to_numeric(long["timestamp"], errors="coerce")
    wide = long.pivot_table(index="timestamp", columns="kpi_name", values="value", aggfunc="mean").sort_index()
    wide = wide.reset_index()
    wide.to_csv(output_path, index=False)
    return {"files": len(frames), "rows": len(wide), "metrics": len(wide.columns) - 1, "output": str(output_path)}


def prepare_aiopsarena_case(archive_path: str, output_path: str, case_prefix: str = "Case-1") -> dict:
    """Prepare timestamped metrics and event labels from one AIOpsArena case ZIP.

    Per-file service instances are averaged at each timestamp. Fault intervals come
    only from the bundle's groundtruth.json (start timestamp + duration seconds).
    Logs/traces remain archived and are not loaded into memory.
    """
    import json
    import zipfile
    from io import TextIOWrapper
    from pathlib import Path

    archive = zipfile.ZipFile(archive_path)
    truth_path = f"{case_prefix}/groundtruth/groundtruth.json"
    truth = json.loads(archive.read(truth_path))
    metric_frames = []
    names = [n for n in archive.namelist() if n.startswith(f"{case_prefix}/metric/") and n.lower().endswith(".csv")]
    for name in names:
        frame = pd.read_csv(TextIOWrapper(archive.open(name), encoding="utf-8"))
        if not {"timestamp", "cmdb_id", "kpi_name", "value"}.issubset(frame.columns):
            continue
        frame["timestamp"] = pd.to_numeric(frame["timestamp"], errors="coerce")
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        frame = frame.dropna(subset=["timestamp", "value"])
        if frame.empty:
            continue
        grouped = frame.groupby(["timestamp", "kpi_name"], as_index=False)["value"].mean()
        metric_frames.append(grouped)
    if not metric_frames:
        raise ValueError(f"No timestamp/cmdb_id/kpi_name/value metrics in {archive_path}")
    long = pd.concat(metric_frames, ignore_index=True).groupby(["timestamp", "kpi_name"], as_index=False)["value"].mean()
    wide = long.pivot(index="timestamp", columns="kpi_name", values="value").sort_index().reset_index()
    wide.columns.name = None
    wide["fault_label"] = "normal"
    wide["fault_type"] = "normal"
    for start, kind, duration in zip(truth["timestamp"], truth["failure_type"], truth["duration"]):
        active = wide["timestamp"].between(float(start), float(start) + float(duration), inclusive="left")
        wide.loc[active, "fault_label"] = str(kind)
        wide.loc[active, "fault_type"] = str(kind)
    wide["experiment_id"] = Path(archive_path).stem.lower().replace("-", "_")
    wide["dataset"] = "AIOpsArena"
    timestamps = wide["timestamp"].sort_values().drop_duplicates()
    intervals = timestamps.diff().dropna()
    result = {
        "source": str(archive_path), "ground_truth_events": len(truth["timestamp"]),
        "files_read": len(metric_frames), "rows": len(wide), "metric_columns": len(wide.columns) - 5,
        "median_sampling_interval_seconds": float(intervals.median()) if not intervals.empty else None,
        "label_counts": {str(key): int(value) for key, value in wide["fault_label"].value_counts().items()},
    }
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wide.to_csv(output_path, index=False)
    result["output"] = str(output_path)
    return result


def prepare_gaia_metric_detection(archive_path: str, output_path: str, max_series: int | None = None) -> dict:
    """Stream GAIA Companion_Data metric_detection series to a common labeled CSV.

    Original per-file boundaries are retained as experiment_id for series-level
    holdouts. Labels 0/1 are mapped directly to normal/anomaly. No row-wise joins.
    """
    import zipfile
    from collections import Counter
    from io import TextIOWrapper
    from pathlib import Path

    archive = zipfile.ZipFile(archive_path)
    members = sorted(name for name in archive.namelist() if name.lower().endswith(".csv"))
    if max_series is not None and max_series < len(members):
        directories: dict[str, list[str]] = {}
        for name in members:
            group = name.split("/")[1] if len(name.split("/")) > 2 else "unknown"
            directories.setdefault(group, []).append(name)
        selected = []
        while len(selected) < max_series and any(directories.values()):
            for group in sorted(directories):
                if directories[group] and len(selected) < max_series:
                    selected.append(directories[group].pop(0))
        members = sorted(selected)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()
    row_count = 0
    label_counts = Counter()
    series_count = 0
    sample_deltas = []
    for name in members:
        frame = pd.read_csv(TextIOWrapper(archive.open(name), encoding="utf-8"))
        if not {"timestamp", "value", "label"}.issubset(frame.columns):
            continue
        frame["timestamp"] = pd.to_numeric(frame["timestamp"], errors="coerce")
        frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
        label = pd.to_numeric(frame["label"], errors="coerce").fillna(0).astype(int)
        frame = frame.dropna(subset=["timestamp", "value"]).copy()
        frame["fault_label"] = label.loc[frame.index].map(lambda value: "anomaly" if value > 0 else "normal")
        frame["experiment_id"] = name
        frame["source_file"] = name
        frame["dataset"] = "GAIA_metric_detection"
        frame["metric_group"] = name.split("/")[1] if len(name.split("/")) > 2 else "unknown"
        frame = frame[["timestamp", "value", "fault_label", "experiment_id", "source_file", "dataset", "metric_group"]]
        frame.to_csv(output, mode="a", header=not output.exists(), index=False)
        counts = frame["fault_label"].value_counts()
        label_counts.update(counts.to_dict())
        row_count += len(frame)
        series_count += 1
        deltas = pd.to_numeric(frame["timestamp"], errors="coerce").diff().dropna()
        if not deltas.empty:
            sample_deltas.append(float(deltas.median()))
    return {
        "source": str(archive_path), "series": series_count, "rows": row_count,
        "label_counts": dict(label_counts), "median_series_sampling_interval_ms": float(pd.Series(sample_deltas).median()) if sample_deltas else None,
        "output": str(output),
    }
