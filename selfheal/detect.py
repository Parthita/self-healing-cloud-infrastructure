import argparse
import joblib
import pandas as pd
from .features import build_features

def score(input_path: str):
    frame = pd.read_csv(input_path)
    features = build_features(frame)
    model = joblib.load("models/isolation_forest.joblib")
    frame["anomaly_score"] = -model.decision_function(features)
    frame["is_anomaly"] = model.predict(features) == -1
    predictor_path = "models/failure_predictor.joblib"
    try:
        predictor = joblib.load(predictor_path)
        frame["failure_probability"] = predictor.predict_proba(features)[:, 1]
    except FileNotFoundError:
        frame["failure_probability"] = None
    print(frame.tail(10).to_string(index=False))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/telemetry.csv")
    args = parser.parse_args()
    score(args.input)
