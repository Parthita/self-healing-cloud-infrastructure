import numpy as np
import pandas as pd

DEFAULT_METRICS = [
    "cpu_cores", "memory_bytes", "pod_restarts", "http_requests_per_second",
    "http_5xx_per_second", "request_latency_p95_seconds",
]
META_COLUMNS = {"timestamp", "fault_label", "experiment_id", "dataset", "source_file", "label"}


def metric_columns(frame: pd.DataFrame) -> list[str]:
    columns = [c for c in DEFAULT_METRICS if c in frame]
    columns += [c for c in frame.select_dtypes(include=["number"]).columns if c not in columns and c not in META_COLUMNS]
    return columns


def build_features(frame: pd.DataFrame, window: int = 12, columns: list[str] | None = None) -> pd.DataFrame:
    if window < 1:
        raise ValueError("window must be positive")
    columns = columns or metric_columns(frame)
    if not columns:
        raise ValueError("No numeric telemetry columns found")
    data = frame.copy()
    engineered = {}
    groups = data["experiment_id"].fillna("single-run") if "experiment_id" in data else pd.Series("single-run", index=data.index)
    for col in columns:
        series = pd.to_numeric(data[col], errors="coerce") if col in data else pd.Series(np.nan, index=data.index)
        series = series.groupby(groups, sort=False).ffill().fillna(0)
        mean = series.groupby(groups, sort=False).rolling(window, min_periods=1).mean().reset_index(level=0, drop=True)
        maximum = series.groupby(groups, sort=False).rolling(window, min_periods=1).max().reset_index(level=0, drop=True)
        slope = series.groupby(groups, sort=False).diff().groupby(groups, sort=False).rolling(window, min_periods=2).mean().reset_index(level=0, drop=True)
        engineered[f"{col}_mean"] = mean.reindex(data.index)
        engineered[f"{col}_max"] = maximum.reindex(data.index)
        engineered[f"{col}_slope"] = slope.reindex(data.index).fillna(0)
    out = pd.DataFrame(engineered, index=data.index)
    return out.replace([np.inf, -np.inf], 0).fillna(0)
