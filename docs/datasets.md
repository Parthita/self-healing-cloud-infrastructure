# Research data sources and preparation

Dataset artifacts are downloaded under data/raw/, are excluded from Git, and are not redistributed by this project. Preparation scripts retain source labels and file provenance; they do not manufacture missing labels.

## Source assessment

| Source | Structure and documented coverage | Sampling / labels | License and project use |
|---|---|---|---|
| [AIOpsArena dataset](https://github.com/AIOpsArena/dataset) | single/ and complex/ scenario cases; metric, trace, and log CSVs. The README describes three days of data, 15 container and 10 service metrics, and pod, CPU, memory, network, and HTTP faults. | Long-form metrics: timestamp, cmdb_id, kpi_name, value; one-minute sampling. Traces and logs have separate schemas. The repo says injection ground truth is provided; inspect each scenario's exact label files before joining. | No license file or terms are declared in the repository README. The script downloads one selected scenario; consult maintainers before redistribution or commercial use. Primary infrastructure fault source. |
| [GAIA DataSet](https://github.com/CloudWise-OpenSource/GAIA-DataSet) | MicroSS has metric, trace, business, run metadata and a system description. Companion_Data offers metric_detection.zip, metric_forecast.zip, and log.zip. The README reports 6,500+ metrics, 7M log items and two weeks of MicroSS telemetry; v1.10 added August 2021. | MicroSS metrics use one timestamp/value per metric file; timestamps are milliseconds. Traces have timestamps, service/span/parent IDs, start/end times, URL, status and message. Companion metric_detection files have timestamp,value,label columns and point labels. This selected archive observed 279 CSVs and native intervals mostly at five minutes, with some one-minute series. | The repo declares GPL-2.0. Keep license attribution with derived outputs. Metric detection supports a separate anomaly experiment; forecast/logs/trace modalities remain separate. Do not merge directly with AIOpsArena labels. |
| [AIOps Challenge 2020](https://github.com/NetManAIOps/AIOps-Challenge-2020-Data) | Stage one has a ZIP containing dated archives with business metrics, infrastructure metrics and traces, plus a fault summary CSV. Stage two is unavailable. | Fault summary records time, type and location. The repository summary does not state sampling intervals; inspect each table and retain native cadence. | README permits non-commercial scientific research/classroom use unless otherwise agreed. Download requires explicit non-commercial-use flag; kept separate and not used in cross-source model training. |

The Challenge 2020 Tsinghua share currently reports the item is unavailable. The official Google Drive link responds with a virus-scan confirmation form; following its hidden fields reveals an archive size of 3,084,639,115 bytes (about 2.87 GiB). The downloader refuses this above its default 2,048 MiB cap, supports resume, and verifies the source README's MD5 fac7fe1b4e048c81ef88874334b73534. It was not downloaded because the only stage-one archive is large, limited to non-commercial use, and unnecessary for the chosen experiments.

## Fetch a selected subset

Use the acquisition script to fetch one AIOpsArena case, one GAIA subset, or the Challenge 2020 archive. AIOpsArena and GAIA companion ZIPs are fetched as individual Git LFS objects with SHA-256 and ZIP integrity checks. GAIA MicroSS uses sparse checkout and includes multiple modalities, so it can require substantial disk space. The challenge ZIP may be large and needs Google Drive access.

The AIOpsArena converter reads timestamp, cmdb_id, kpi_name, value files from the archive, pivots measurements to timestamped columns, and joins only the bundle's actual ground-truth intervals. The GAIA converter streams each timestamp,value,label CSV independently and preserves its file as an experiment group. Neither converter joins different datasets or invents labels.

```bash
python scripts/fetch_datasets.py aiopsarena --scenario single/case1
python -c 'from selfheal.dataset import prepare_aiopsarena_case; print(prepare_aiopsarena_case("data/raw/aiopsarena/single/case1/Case-1.zip", "data/processed/aiopsarena-single-case1.csv"))'
python scripts/fetch_datasets.py gaia --part metrics
python -c 'from selfheal.dataset import prepare_gaia_metric_detection; print(prepare_gaia_metric_detection("data/raw/gaia/Companion_Data/metric_detection.zip", "data/processed/gaia-metric-detection.csv"))'
python -m selfheal.evaluation --input data/processed/gaia-metric-detection.csv --output reports/gaia-metric-detection.json --no-predict
python scripts/fetch_datasets.py challenge2020 --accept-noncommercial-use --inspect-only
```

For live Kubernetes experiments, selfheal.collector and selfheal.faults record project-run telemetry and experiment start/end times. These are distinct from public benchmark measurements. Synthetic data is not used for research claims.

