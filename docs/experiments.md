# Experiments and measured results

## Public benchmark: AIOpsArena single/case1

### Data actually inspected

Acquisition: official AIOpsArena Git LFS object single/case1/Case-1.zip. Compressed size is 126,544,106 bytes; SHA-256 is d2cfb8bfdf0820524ef1317bcc74febeb1dd1293109348d23a5f05c9e4cf7e2b. All four source bundles are 451,809,723 bytes (complex/case1), 158,850,004 (complex/case2), 126,544,106 (single/case1), and 81,284,534 (single/case2) compressed. The selected archive has 37 ZIP members and 982,207,449 uncompressed bytes: 27 metric CSVs, a groundtruth.json, trace.csv (~499 MB) and log.csv (~244 MB). The preparation workflow reads metric members only, so traces/logs are not extracted. The 27 metric CSVs have timestamp, cmdb_id, kpi_name, value columns. Ground truth contains three (timestamp, service, cmdb_id, failure_type, duration) intervals: CPU, memory and network loss. This case's measured median cadence is 15 seconds, despite the dataset README's general 60-second statement.

Prepared output: 2,241 timestamp rows, 43 aggregated metric columns, 2,125 normal rows; labels: CPU 36, memory 40, loss 40. Each fault interval uses the bundle start timestamp and duration in seconds. Measurements aggregate service instances by timestamp and KPI; labels are kept from the source truth. No synthetic samples were added.

### Method

Features are rolling mean, max and slope over 12 samples. Prediction target is a fault beginning within the next 12 samples (three minutes at this case's measured cadence), reset per experiment ID. The one case is not multiple independent runs, so a chronological holdout was used: 1,332 train rows, a 12-row purge, and 897 future test rows. Feature/label construction uses no future window that crosses the purge. Isolation Forest fits only normal training rows; its threshold is the training normal-score 95th percentile. The supervised anomaly baseline is class-balanced logistic regression. The future-failure model is class-balanced Random Forest. Report thresholds are fixed at 0.5 for displayed classifiers; no held-out threshold optimization was performed.

### Measured held-out metrics

| Task / model | Precision | Recall | F1 | PR-AUC | False positive rate | False alarms/hour |
|---|---:|---:|---:|---:|---:|---:|
| Anomaly: standardized logistic baseline | 0.0760 | 0.5000 | 0.1320 | 0.2423 | 0.2835 | 68.05 |
| Anomaly: Isolation Forest | 0.0446 | 1.0000 | 0.0854 | 0.3556 | 1.0000 | 240.00 |
| Predict next 3 min: Random Forest | 0.0569 | 1.0000 | 0.1076 | 0.0479 | 1.0000 | 240.00 |

These actual results are poor at the operating threshold: the tree predictor and Isolation Forest flagged every negative test sample. The best PR-AUC belongs to Isolation Forest, but that ranking does not make it usable as an alert threshold. The logistic baseline has fewer false alarms but still produces about 68 per hour. No autonomous action should be based on these benchmark scores.

### Reproduce

```bash
python scripts/fetch_datasets.py aiopsarena --scenario single/case1
python -c 'from selfheal.dataset import prepare_aiopsarena_case; print(prepare_aiopsarena_case("data/raw/aiopsarena/single/case1/Case-1.zip", "data/processed/aiopsarena-single-case1.csv"))'
python -m selfheal.evaluation --input data/processed/aiopsarena-single-case1.csv --output reports/aiopsarena-case1.json --horizon-samples 12
```

The small measured JSON summary is committed at reports/aiopsarena-case1.json. Dataset and processed CSV are local ignored artifacts, not Git content.

## Local Kubernetes experiments

The repository provides pod deletion, transient memory pressure, a bounded retained-memory leak, and HTTP 5xx injection. Ground truth logs planned/actual start and end times with experiment IDs. The deployment uses one demo replica, a 256 MiB memory cap, bounded 176 MiB leak endpoint, and probes. A rollout restart should release that process memory; a verifier checks independent Prometheus traffic, error rate and memory afterward.

No local Kubernetes experiment or recovery metric is claimed from this workspace: Docker, kind, kubectl and Helm were absent. Run the README demo on a machine with these tools and retain its ground_truth.jsonl and audit.jsonl before reporting detection/recovery time or success rate.

## GAIA Companion metric detection

The selected official archive is 12,811,586 bytes compressed and 73,977,101 bytes expanded (local SHA-256: 76b63dcc0e43ee87bf52a884c652f8106365b4e27807569dd4dde1c8a2e02016; the source does not publish a checksum). It contains 279 CSV series (2,833,638 rows total) split across partially stationary, low signal-to-noise, periodic, changepoint, staircase, concept drift and linear groups. Headers are timestamp,value,label. Observed labels are 2,811,494 normal points and 22,144 anomaly points (0.7815%). A full timestamp scan counted 2,782,826 five-minute intervals, 49,655 one-minute intervals, and 878 intervals with one- or two-second timestamp jitter. Each source file is retained as its own experiment group for holdout splitting. This is a point-anomaly task, not infrastructure fault localization or recovery evidence, so the GAIA workflow disables future-failure prediction and is reported separately.

### Measured group-held-out results

| Model | Precision | Recall | F1 | PR-AUC | False positive rate | False alarms/hour |
|---|---:|---:|---:|---:|---:|---:|
| Logistic baseline | 0.00883 | 0.9942 | 0.01750 | 0.01305 | 0.9023 | 10.83 |
| Isolation Forest | 0.00079 | 0.00885 | 0.00145 | 0.00718 | 0.09084 | 1.09 |

The test holdout contains 70 source series and 704,114 rows; training contains 209 series and 2,129,524 rows. GAIA anomalies are rare (0.78% overall). Both methods performed poorly at the fixed 0.5 score threshold: logistic regression recalled most labeled points but generated many false alarms, while Isolation Forest had a lower false alarm rate but missed nearly all anomalies. These source point labels are not Kubernetes failure events and cannot validate recovery.

## Limitations

- One case and three events cannot support cross-run or cross-system generalization.
- Multi-class fault labels are collapsed to fault/normal for the first evaluation.
- Service/KPI aggregation reduces topology information; traces and logs are available but not joined into this metric-only result.
- Metric names include cumulative counters; a future study should derive rates and align trace/log evidence using timestamps and service IDs.
- AIOpsArena does not declare a license in the repository README. Consult maintainers about reuse/redistribution. No result claims are made for GAIA or Challenge 2020 until their separate data workflows are run.

