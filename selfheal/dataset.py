import pandas as pd

def label_future_failures(frame: pd.DataFrame, horizon_samples: int = 12) -> pd.Series:
    # Target=1 when any non-normal labeled sample appears in the next horizon.
    fault = frame["fault_label"].fillna("normal").ne("normal").astype(int)
    future = pd.concat([fault.shift(-step) for step in range(1, horizon_samples + 1)], axis=1)
    return future.max(axis=1).fillna(0).astype(int)
