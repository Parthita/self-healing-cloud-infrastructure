"""Run leakage-aware grouped experiments on labeled telemetry CSV files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .dataset import label_future_failures
from .features import build_features, metric_columns


def _split_groups(frame: pd.DataFrame, labels: pd.Series, groups: pd.Series, purge: int = 12):
    if groups.nunique() >= 2:
        splitter = GroupShuffleSplit(n_splits=40, test_size=0.25, random_state=42)
        for train, test in splitter.split(frame, labels, groups):
            if labels.iloc[train].nunique() == 2 and labels.iloc[test].nunique() == 2:
                return train, test, "group_holdout"
        raise ValueError("Could not make a group-disjoint split containing both classes; add labeled independent runs")
    # A single public case has no independent run IDs. Use a chronological holdout
    # with a rolling-window purge; results remain within-case evidence only.
    for fraction in (0.6, 0.65, 0.7, 0.75):
        cut = int(len(frame) * fraction)
        train = np.arange(max(0, cut - purge))
        test = np.arange(cut, len(frame))
        if len(train) and labels.iloc[train].nunique() == 2 and labels.iloc[test].nunique() == 2:
            return train, test, "chronological_within_case_purged"
    raise ValueError("Could not create a purged chronological holdout with both classes")


def _metrics(y_true, scores, threshold: float, sampling_seconds: float = 60.0) -> dict:
    pred = np.asarray(scores) >= threshold
    negatives = max(1, int((np.asarray(y_true) == 0).sum()))
    return {
        "precision": float(precision_score(y_true, pred, zero_division=0)),
        "recall": float(recall_score(y_true, pred, zero_division=0)),
        "f1": float(f1_score(y_true, pred, zero_division=0)),
        "pr_auc": float(average_precision_score(y_true, scores)) if len(set(y_true)) == 2 else None,
        "false_positive_rate": float(((pred) & (np.asarray(y_true) == 0)).sum() / negatives),
        "false_alarms_per_hour": float(((pred) & (np.asarray(y_true) == 0)).sum() / max(negatives * sampling_seconds / 3600, 1e-9)),
    }


def evaluate(input_path: str, output_path: str, horizon_samples: int = 12, include_prediction: bool = True) -> dict:
    frame = pd.read_csv(input_path)
    if "fault_label" not in frame:
        raise ValueError("Input CSV needs fault_label values from a known experiment schedule or benchmark annotations")
    if "timestamp" in frame:
        frame = frame.sort_values(["experiment_id", "timestamp"] if "experiment_id" in frame else ["timestamp"]).reset_index(drop=True)
    groups = frame["experiment_id"].fillna("unassigned") if "experiment_id" in frame else pd.Series("single", index=frame.index)
    columns = metric_columns(frame)
    X = build_features(frame, columns=columns)
    current = frame["fault_label"].fillna("normal").ne("normal").astype(int)
    future = label_future_failures(frame, horizon_samples=horizon_samples) if include_prediction else None
    train, test, split_mode = _split_groups(frame, current, groups)
    if "timestamp" in frame and len(test) > 1:
        test_frame = frame.iloc[test].copy()
        test_frame["_group"] = groups.iloc[test].to_numpy()
        numeric_time = pd.to_numeric(test_frame["timestamp"], errors="coerce")
        if numeric_time.notna().sum() == len(test_frame):
            diffs = numeric_time.groupby(test_frame["_group"], sort=False).diff().dropna()
            median_interval = float(diffs.median())
            sampling_seconds = median_interval / 1000 if median_interval > 10_000 else median_interval
        else:
            datetime_time = pd.to_datetime(test_frame["timestamp"], utc=True, errors="coerce")
            diffs = datetime_time.groupby(test_frame["_group"], sort=False).diff().dt.total_seconds().dropna()
            sampling_seconds = float(diffs.median()) if not diffs.empty else 60.0
    else:
        sampling_seconds = 60.0

    # Anomaly detection is fitted only on normal training rows; threshold is selected
    # using training scores and is never tuned against the held-out incidents.
    normal_train = train[current.iloc[train].to_numpy() == 0]
    if len(normal_train) < 10:
        raise ValueError("At least 10 normal training samples are required for anomaly baselines")
    z = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=500))
    z.fit(X.iloc[train], current.iloc[train])
    z_scores = z.predict_proba(X.iloc[test])[:, 1]
    anomaly = IsolationForest(n_estimators=200, contamination="auto", random_state=42, n_jobs=-1)
    anomaly.fit(X.iloc[normal_train])
    train_anomaly = -anomaly.decision_function(X.iloc[normal_train])
    threshold = float(np.quantile(train_anomaly, 0.95))
    anomaly_scores = -anomaly.decision_function(X.iloc[test])
    anomaly_probability = 1.0 / (1.0 + np.exp(-(anomaly_scores - threshold)))

    predictor = RandomForestClassifier(
        n_estimators=300, min_samples_leaf=2, class_weight="balanced", random_state=42, n_jobs=-1
    )
    # Only rows outside a fault can be asked whether one is coming.
    if include_prediction:
        early_train = train[future.iloc[train].notna().to_numpy()]
        early_test = test[future.iloc[test].notna().to_numpy()]
    if not include_prediction:
        prediction_result = {"status": "not_evaluated", "reason": "This source workflow supports point anomaly labels only"}
    elif future.iloc[early_train].nunique() < 2 or future.iloc[early_test].nunique() < 2:
        prediction_result = {"status": "skipped", "reason": "future label needs both classes in train and held-out runs"}
    else:
        predictor.fit(X.iloc[early_train], future.iloc[early_train].astype(int))
        scores = predictor.predict_proba(X.iloc[early_test])[:, list(predictor.classes_).index(1)]
        truth = future.iloc[early_test].astype(int)
        prediction_result = {"status": "measured", "train_rows": len(early_train), "test_rows": len(early_test),
                             "positive_test_rows": int(truth.sum()), **_metrics(truth, scores, 0.5, sampling_seconds)}

    train_groups = sorted(map(str, groups.iloc[train].unique()))
    test_groups = sorted(map(str, groups.iloc[test].unique()))
    split_description = (
        "Independent source series are held out by experiment ID."
        if split_mode == "group_holdout"
        else "One source run uses a purged chronological holdout; results are within-case only."
    )
    report = {
        "input": str(input_path), "rows": len(frame), "experiments": int(groups.nunique()),
        "split_mode": split_mode, "split_seed": 42, "test_fraction": 0.25,
        "sampling_interval_seconds": sampling_seconds,
        "features": columns, "split": {
            "train_group_count": len(train_groups), "test_group_count": len(test_groups),
            "train_group_ids_sha256": hashlib.sha256("\n".join(train_groups).encode()).hexdigest(),
            "test_group_ids_sha256": hashlib.sha256("\n".join(test_groups).encode()).hexdigest(),
            "train_rows": len(train), "test_rows": len(test),
        },
        "anomaly_detection": {
            "scaled_logistic_baseline": {"status": "measured", **_metrics(current.iloc[test], z_scores, 0.5, sampling_seconds)},
            "isolation_forest": {"status": "measured", "threshold_quantile": 0.95,
                                 **_metrics(current.iloc[test], anomaly_probability, 0.5, sampling_seconds)},
        },
        "failure_prediction": prediction_result,
        "limitations": [split_description,
                        "Detection time and recovery time require wall-clock event and action timestamps and are not inferred from labels."],
    }
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/processed/telemetry.csv")
    parser.add_argument("--output", default="reports/evaluation.json")
    parser.add_argument("--horizon-samples", type=int, default=12)
    parser.add_argument("--no-predict", action="store_true", help="Evaluate only source-supported point anomaly labels")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.input, args.output, args.horizon_samples, not args.no_predict), indent=2))
