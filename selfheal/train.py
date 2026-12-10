import argparse
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import GroupShuffleSplit

from .features import build_features
from .dataset import label_future_failures

def train(input_path: str):
    frame = pd.read_csv(input_path)
    features = build_features(frame)
    normal = frame["fault_label"].fillna("normal").eq("normal")
    if normal.sum() < 20:
        raise ValueError("Collect at least 20 normal samples before training Isolation Forest.")
    anomaly = IsolationForest(n_estimators=200, contamination="auto", random_state=42)
    anomaly.fit(features.loc[normal])
    Path("models").mkdir(exist_ok=True)
    joblib.dump(anomaly, "models/isolation_forest.joblib")

    y = label_future_failures(frame)
    if y.nunique() < 2:
        print("Prediction model skipped: dataset has only one target class.")
        return
    groups = frame.get("experiment_id", pd.Series(range(len(frame))))
    split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    train_idx, test_idx = next(split.split(features, y, groups))
    classifier = RandomForestClassifier(
        n_estimators=300, class_weight="balanced", random_state=42,
        min_samples_leaf=2, n_jobs=-1,
    )
    classifier.fit(features.iloc[train_idx], y.iloc[train_idx])
    pred = classifier.predict(features.iloc[test_idx])
    print(classification_report(y.iloc[test_idx], pred, zero_division=0))
    joblib.dump(classifier, "models/failure_predictor.joblib")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/telemetry.csv")
    args = parser.parse_args()
    train(args.input)
