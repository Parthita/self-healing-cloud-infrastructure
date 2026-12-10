import numpy as np
import pandas as pd

METRICS = [
    "cpu_cores", "memory_bytes", "pod_restarts",
    "http_requests_per_second", "http_5xx_per_second",
    "request_latency_p95_seconds",
]

def build_features(frame: pd.DataFrame, window: int = 12) -> pd.DataFrame:
    data = frame.copy()
    for col in METRICS:
        data[col] = pd.to_numeric(data[col], errors="coerce").ffill().fillna(0)
    out = pd.DataFrame(index=data.index)
    for col in METRICS:
        series = data[col]
        out[f"{col}_mean"] = series.rolling(window, min_periods=1).mean()
        out[f"{col}_max"] = series.rolling(window, min_periods=1).max()
        out[f"{col}_slope"] = series.diff().rolling(window, min_periods=2).mean().fillna(0)
    return out.replace([np.inf, -np.inf], 0).fillna(0)
