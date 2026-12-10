import argparse
import json
from pathlib import Path

import joblib
import pandas as pd

from .features import build_features


def score(input_path: str):
    frame = pd.read_csv(input_path)
    schema_path = Path("models/schema.json")
    schema = json.loads(schema_path.read_text()) if schema_path.exists() else {}
    features = build_features(frame, columns=schema.get("metric_columns"))
    model = joblib.load("models/isolation_forest.joblib")
    frame["anomaly_score"] = -model.decision_function(features)
    frame["is_anomaly"] = model.predict(features) == -1
    predictor_path = Path("models/failure_predictor.joblib")
    try:
        predictor = joblib.load(predictor_path)
        classes = list(predictor.classes_)
        frame["failure_probability"] = predictor.predict_proba(features)[:, classes.index(1)] if 1 in classes else 0.0
    except FileNotFoundError:
        frame["failure_probability"] = None
    print(frame.tail(10).to_string(index=False))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/telemetry.csv")
    args = parser.parse_args()
    score(args.input)
