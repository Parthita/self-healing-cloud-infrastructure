# Research data sources and preparation

## Dataset sharing and actual use

The public benchmark downloads and prepared tables remain under ignored `data/`; GitHub contains preprocessing/evaluation code, measured reports, and project-owned local observations. This makes the repository clone small and avoids redistributing data where source rights are unclear. The project-owned datasets are shared under `datasets/local-kubernetes/`.

| Dataset | Downloaded here? | Used for | Included in GitHub? |
|---|---|---|---|
| AIOpsArena `single/case1` | Yes: 126,544,106-byte archive; processed into 2,241 rows | Offline anomaly and near-term failure evaluation; the local saved model artifacts were trained from this prepared case | No raw/prepared data. The source has no license statement in its repository README and the archive exceeds GitHub's normal 100 MB file limit. The measured report and exact fetch/prepare commands are committed. |
| GAIA Companion `metric_detection` | Yes: 12,811,586-byte archive; processed into 2,833,638 rows | Separate group-held-out point-anomaly evaluation only; not used to train the failure predictor or live Kubernetes controller | No. The processed CSV is ~737 MB. The source repo contains a GPL-2.0 `LICENSE`, while its README says Apache-2.0; resolve that inconsistency before rehosting. Use its official source link. |
| Project local kind smoke | Yes: one live memory-leak run | Demonstrates fault-time labeling and recovery evidence | Yes: curated 22-row telemetry, ground truth, metadata and caveats are committed. |
| Project local kind trial set | Yes: 24 live runs (four each for five fault types, four no-injection controls) | Local-feature logistic and Isolation Forest anomaly baselines, Random Forest failure prediction, plus one complete LLM → review → policy → restart → verify path | Yes: 317 measured rows, ground truth, manifest, grouped model evaluation, and sanitized audit evidence are committed. Four runs per injected fault remain too few for production claims. |

**Are those models used by the running demo? No.** AIOpsArena has different features and metric names from the local Prometheus collector. The benchmark artifacts are local outputs; `models/schema.json` records their AIOpsArena training source. The local 24-run set was separately fit and evaluated with run-group holdout. On its 62-row test set, logistic anomaly detection measured 0.571 precision, 0.267 recall, and 0.188 false-positive rate; Isolation Forest measured 0.200 precision, 0.033 recall, and 0.125 false-positive rate; Random Forest failure prediction measured 0.800 precision, 0.216 recall, and 0.080 false-positive rate. These are one small fixed split, with possible carryover in earlier runs. Neither benchmark nor local ML artifact is wired into live recovery. The live controller uses deterministic thresholds, a linear memory trend, LLM diagnosis, and the policy gate. GAIA's point-anomaly data is not a near-term Kubernetes failure target. Do not combine these datasets or describe the benchmark models as validated on the live cluster.

Preparation scripts retain source labels and file provenance; they do not manufacture missing labels.

## Source assessment

| Source | Structure and documented coverage | Sampling / labels | License and project use |
|---|---|---|---|
| [AIOpsArena dataset](https://github.com/AIOpsArena/dataset) | single/ and complex/ scenario cases; metric, trace, and log CSVs. The README describes three days of data, 15 container and 10 service metrics, and pod, CPU, memory, network, and HTTP faults. | Long-form metrics: timestamp, cmdb_id, kpi_name, value; one-minute sampling. Traces and logs have separate schemas. The repo says injection ground truth is provided; inspect each scenario's exact label files before joining. | No license file or terms are declared in the repository README. Download from the official source; do not rehost before rights are clarified. Primary infrastructure fault source. |
| [GAIA DataSet](https://github.com/CloudWise-OpenSource/GAIA-DataSet) | MicroSS has metric, trace, business, run metadata and a system description. Companion_Data offers metric_detection.zip, metric_forecast.zip, and log.zip. The README reports 6,500+ metrics, 7M log items and two weeks of MicroSS telemetry; v1.10 added August 2021. | MicroSS metrics use one timestamp/value per metric file; timestamps are milliseconds. Traces have timestamps, service/span/parent IDs, start/end times, URL, status and message. Companion metric_detection files have timestamp,value,label columns and point labels. This selected archive observed 279 CSVs and native intervals mostly at five minutes, with some one-minute series. | The checked-in `LICENSE` is GPL-2.0, but the README states Apache-2.0. The discrepancy needs clarification before redistribution. Metric detection was evaluated separately; forecast/logs/trace modalities remain separate. Do not merge directly with AIOpsArena labels. |
| [AIOps Challenge 2020](https://github.com/NetManAIOps/AIOps-Challenge-2020-Data) | Stage one has a ZIP containing dated archives with business metrics, infrastructure metrics and traces, plus a fault summary CSV. Stage two is unavailable. | Fault summary records time, type and location. The repository summary does not state sampling intervals; inspect each table and retain native cadence. | README permits non-commercial scientific research/classroom use unless otherwise agreed. Download requires explicit non-commercial-use flag; kept separate and not used in cross-source model training. |

The Challenge 2020 Tsinghua share currently reports the item is unavailable. The official Google Drive link responds with a virus-scan confirmation form; following its hidden fields reveals an archive size of 3,084,639,115 bytes (about 2.87 GiB). The downloader refuses this above its default 2,048 MiB cap, supports resume, and verifies the source README's MD5 fac7fe1b4e048c81ef88874334b73534. It was not downloaded because the only stage-one archive is large, limited to non-commercial use, and unnecessary for the chosen experiments.

## Fetch a selected subset

Use the acquisition script to fetch one AIOpsArena case, one GAIA subset, or the Challenge 2020 archive. AIOpsArena and GAIA companion ZIPs are fetched as individual Git LFS objects with SHA-256 and ZIP integrity checks. GAIA MicroSS uses sparse checkout and includes multiple modalities, so it can require substantial disk space. The challenge ZIP may be large and needs Google Drive access.

The AIOpsArena converter reads timestamp, cmdb_id, kpi_name, value files from the archive, pivots measurements to timestamped columns, and joins only the bundle's actual ground-truth intervals. The GAIA converter streams each timestamp,value,label CSV independently and preserves its file as an experiment group. Neither converter joins different datasets or invents labels.

```bash
python scripts/fetch_datasets.py aiopsarena --scenario single/case1
python -c 'from selfheal.dataset import prepare_aiopsarena_case; print(prepare_aiopsarena_case("data/raw/aiopsarena/single/case1/Case-1.zip", "data/processed/aiopsarena-single-case1.csv"))'
python -m selfheal.evaluation --input data/processed/aiopsarena-single-case1.csv --output reports/aiopsarena-case1.json --horizon-samples 12
python -m selfheal.train --input data/processed/aiopsarena-single-case1.csv --horizon-samples 12
python -m selfheal.detect --input data/processed/aiopsarena-single-case1.csv
python scripts/fetch_datasets.py gaia --part metrics
python -c 'from selfheal.dataset import prepare_gaia_metric_detection; print(prepare_gaia_metric_detection("data/raw/gaia/Companion_Data/metric_detection.zip", "data/processed/gaia-metric-detection.csv"))'
python -m selfheal.evaluation --input data/processed/gaia-metric-detection.csv --output reports/gaia-metric-detection.json --no-predict
python scripts/fetch_datasets.py challenge2020 --accept-noncommercial-use --inspect-only
```

The AIOpsArena `train` command saves local Isolation Forest and Random Forest `.joblib` files plus a feature schema under ignored `models/`; they are reproducible but not shipped. They do not match the live demo metrics. The GAIA evaluation fits models for its report but does not save or use a Kubernetes predictor.

For live Kubernetes experiments, `selfheal.collector` and `selfheal.faults` record project-run telemetry and experiment start/end times. These are distinct from public benchmark measurements. The 317-row set contains 20 injected-fault trials and four no-injection controls on kind; five trials record a reset, settled baseline, and measured starting state. The measured observations are shared, clearly labeled, and not mixed with public benchmark rows. See [the trial dataset README](../datasets/local-kubernetes/dec11-live-trials/README.md) for counts, reproduction steps, grouped model results, and limitations.

After running scenarios into separate raw telemetry CSVs, rebuild the curated package using only runs marked completed in ground truth:

```bash
python scripts/package_local_trials.py \
  --input data/telemetry-fast.csv data/telemetry-repeats.csv \
    data/telemetry-clean-control.csv data/telemetry-clean-trials.csv \
    data/telemetry-reset-trials.csv \
  --ground-truth data/ground_truth.jsonl \
  --output datasets/local-kubernetes/dec11-live-trials
python -m selfheal.train \
  --input datasets/local-kubernetes/dec11-live-trials/telemetry.csv \
  --report datasets/local-kubernetes/dec11-live-trials/model-evaluation.json \
  --model-dir /tmp/local-kind-models \
  --horizon-samples 3
```

