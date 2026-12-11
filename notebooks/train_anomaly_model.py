"""Train the abnormal-metrics model on RCAEval RE2 Sock Shop. Written to run in Google Colab.

Data: https://zenodo.org/records/14590730 (RE2-SS.zip, 246 MB). Paper: arXiv 2412.17015.
It prints the weights stored in selfheal/anomaly_model.json.
"""
import glob
import hashlib
import json
import os
import pathlib
import urllib.request
import zipfile

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_score, recall_score
from sklearn.model_selection import GroupShuffleSplit

URL = "https://zenodo.org/records/14590730/files/RE2-SS.zip?download=1"
FEATURES = ["cpu_rel", "mem_rel", "rps_rel", "latency_rel", "error_fraction"]
THRESHOLD = 0.5

if not os.path.exists("RE2-SS.zip"):
    urllib.request.urlretrieve(URL, "RE2-SS.zip")
with open("RE2-SS.zip", "rb") as archive:
    assert hashlib.md5(archive.read()).hexdigest() == "bd747a8fc7c5be00c613e13fbf9dd74b"
zipfile.ZipFile("RE2-SS.zip").extractall("data")


def features(cpu, mem, rps, lat, err, base):
    """Each measurement compared with the service's own normal level."""
    return pd.DataFrame({
        "cpu_rel": np.log((cpu + 0.02) / (base["cpu"] + 0.02)),
        "mem_rel": np.log((mem + 1e6) / (base["mem"] + 1e6)),
        "rps_rel": np.log((rps + 0.5) / (base["rps"] + 0.5)),
        "latency_rel": np.log((lat + 0.005) / (base["lat"] + 0.005)),
        "error_fraction": np.clip(err / (rps + 0.1), 0, 1),
    }).clip(-5, 5)


rows = []
for marker in sorted(glob.glob("data/**/inject_time.txt", recursive=True)):
    case = pathlib.Path(marker).parent
    target = case.parent.name.rsplit("_", 1)[0]
    with open(marker) as handle:
        inject = int(handle.read())
    m = pd.read_csv(case / "metrics.csv").iloc[::5]  # One sample every 5 s, as the live system reads.
    for service in {c.split("_", 1)[0] for c in m.columns if c.endswith("_istio-latency-95")}:
        try:
            cpu, mem, rps, lat = (m[f"{service}_{name}"].astype(float) for name in (
                "container-cpu-usage-seconds-total", "container-memory-working-set-bytes",
                "istio-request-total", "istio-latency-95"))
        except KeyError:
            continue
        key = f"{service}_istio-error-total"
        err = m[key].fillna(0) if key in m else rps * 0
        cpu = cpu / 100  # Percent of a core to cores.
        age = m["time"] - m["time"].iloc[0]
        ref = age < 360  # The first six minutes are this service's normal.
        base = {"cpu": cpu[ref].median(), "mem": mem[ref].median(), "rps": rps[ref].median(), "lat": lat[ref].median()}
        f = features(cpu, mem, rps, lat, err, base)
        normal = (age >= 360) & (m["time"] < inject)
        broken = (m["time"] >= inject + 30) & (service == target)
        f["label"] = np.where(broken, 1, np.where(normal, 0, -1))
        f["case"] = str(case)
        rows.append(f[f["label"] >= 0].dropna())

data = pd.concat(rows, ignore_index=True)
train, test = next(GroupShuffleSplit(1, test_size=0.3, random_state=42).split(data, groups=data["case"]))
model = LogisticRegression(class_weight="balanced", max_iter=1000).fit(data.iloc[train][FEATURES], data.iloc[train].label)
flag = model.predict_proba(data.iloc[test][FEATURES])[:, 1] >= THRESHOLD
truth = data.iloc[test].label
print("held-out cases: precision", round(precision_score(truth, flag), 3), "recall", round(recall_score(truth, flag), 3),
      "false positive rate", round(float(flag[truth == 0].mean()), 3))
print(json.dumps({"features": FEATURES, "coefficients": [round(float(c), 6) for c in model.coef_[0]],
                  "intercept": round(float(model.intercept_[0]), 6), "samples": len(data)}))
