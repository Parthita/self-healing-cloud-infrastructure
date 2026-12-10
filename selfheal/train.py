"""Fit final models after the evaluation split has been selected and reported."""
import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier

from .dataset import label_future_failures
from .evaluation import evaluate
from .features import build_features, metric_columns


def train(input_path: str, report_path: str = "reports/evaluation.json", model_dir: str = "models", horizon_samples: int = 12):
    report = evaluate(input_path, report_path, horizon_samples)
    frame = pd.read_csv(input_path)
    if "timestamp" in frame:
        frame = frame.sort_values(["experiment_id", "timestamp"] if "experiment_id" in frame else ["timestamp"]).reset_index(drop=True)
    columns = metric_columns(frame)
    features = build_features(frame, columns=columns)
    current = frame["fault_label"].fillna("normal").ne("normal")
    if int((~current).sum()) < 10:
        raise ValueError("Need at least 10 normal samples to fit the anomaly detector")
    anomaly = IsolationForest(n_estimators=200, contamination="auto", random_state=42, n_jobs=-1)
    anomaly.fit(features.loc[~current])
    Path(model_dir).mkdir(parents=True, exist_ok=True)
    joblib.dump(anomaly, Path(model_dir) / "isolation_forest.joblib")
    future = label_future_failures(frame, horizon_samples=horizon_samples)
    if future.nunique() < 2:
        raise ValueError("Future-failure targets need both classes to fit a predictor")
    predictor = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced", random_state=42, n_jobs=-1)
    predictor.fit(features, future)
    joblib.dump(predictor, Path(model_dir) / "failure_predictor.joblib")
    schema = {"metric_columns": columns, "window": 12, "horizon_samples": horizon_samples, "training_source": str(input_path)}
    (Path(model_dir) / "schema.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    return {"evaluation": report, "models": ["isolation_forest.joblib", "failure_predictor.joblib"], "schema": schema}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/processed/telemetry.csv")
    parser.add_argument("--report", default="reports/evaluation.json")
    parser.add_argument("--model-dir", default="models")
    parser.add_argument("--horizon-samples", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(train(args.input, args.report, args.model_dir, args.horizon_samples), indent=2))
