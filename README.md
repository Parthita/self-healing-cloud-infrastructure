# AI-Powered Self-Healing Cloud Infrastructure

A laptop-sized research prototype that watches a Kubernetes service, diagnoses failures, recovers it under deterministic policy control and verifies the result.

**Observe → Detect → Predict → Diagnose → Plan → Govern → Execute → Verify**

The central rule: **AI proposes, fixed rules decide.** No model receives Kubernetes credentials or execution tools.

Group B07, Department of Computer Science and Engineering, B. P. Poddar Institute of Management and Technology.

## Features

- **Live monitoring** of Prometheus metrics and application logs every 5 seconds.
- **LLM root-cause analysis** that must cite evidence from the incident, with a deterministic rules fallback.
- **Secondary validation** by a decision model, which can hold an action for approval but never permit one.
- **Policy gate** with hard safety limits, plus stricter organisation settings from the web console or API.
- **Recovery actions:** restart, scale out, and rollback to the last healthy release.
- **Short-range forecast** of memory growth, so action can precede failure.
- **Suggested code fix** after a rollback, for developer review; code is never changed automatically.
- **Web console** for incidents, fault injection, deployment, policy and audit trail.
- **Reactive baseline mode** and a trial report for comparing detection and recovery.

## Architecture

```mermaid
flowchart LR
  A[Demo app on Kubernetes] -->|metrics and logs| B[Monitor]
  B --> C[Thresholds, log filter, memory trend]
  C --> D[LLM diagnosis or rules]
  D --> E[Policy gate]
  E -->|allowed| F[Secondary validation]
  E -->|blocked| H[Audit and console]
  F -->|supported| G[Bounded Kubernetes executor]
  F -->|doubted| H
  E -->|approval required| H
  H -->|operator approves| G
  G --> I[Verification from new telemetry]
  I --> H
```

## Abnormal-metrics model

A logistic regression trained in Google Colab on the public [RCAEval](https://zenodo.org/records/14590730) RE2 Sock Shop data ([paper](https://arxiv.org/abs/2412.17015)). It compares CPU, memory, request rate, p95 latency and error share with the service's own recent level, and shows a **model warning** in the console. It never creates an incident or triggers an action. It detects abnormal behaviour; it does not predict failures in advance.

- Training code: [notebooks/train_anomaly_model.py](notebooks/train_anomaly_model.py). Weights: [selfheal/anomaly_model.json](selfheal/anomaly_model.json).
- Held-out public cases (27 of 90): precision 0.984, recall 0.961, false-positive rate 0.004. It also flagged 13% of samples from services that were not faulted, partly knock-on effects.
- Local cluster, one fresh run per fault, 11 December: no warnings in 124 healthy samples (the same samples that set each run's normal level). It warned at 9 s for a memory leak (threshold alert 14 s), 59 s for a gradual leak (164 s) and 10 s for a traffic surge (59 s). A second gradual leak with the monitor running warned at 70 s, with the memory threshold at 199 s. It **missed** connection pool exhaustion, which shows only as errors. The existing memory trend warns about as early on the gradual leak.
- On the older 317-row local set it caught about 10% of fault samples. Many of those runs show no metric change during the fault.

## Failure estimate

While requests still succeed, and only if the model, the logs or the memory trend raise a flag, the decision model is asked at most once a minute whether requests will be failing within two minutes. It runs in the background and triggers nothing. The console shows answers of 30% or more; the audit trail keeps all of them.

Replay of recorded moments on 11 December, one run per fault:

| Recorded moment | Estimate | Requests failed within 2 minutes |
|---|---:|---|
| Gradual leak, 60 / 90 / 120 s after it began | 8% / 48% / 69% | Yes |
| Fast memory leak, 10 s after it began | 4% | Yes |
| Traffic surge, four moments | 2 to 3% | No (the last two records end before 2 minutes) |

It is an opinion that rises as a slow fault develops, not a calibrated probability. These few moments cannot give an accuracy figure. Sudden faults cannot be predicted. It needs `DECIDER_ENABLED=true`. In a live gradual leak with the monitor on, the console showed 81% at 131 seconds.

## Demonstrated failures

One test run each on a local cluster. These show that the paths work; they are not research results.

| Failure | Recovery | Detected | Verified healthy |
|---|---|---|---|
| Gradual memory leak | Early restart from the forecast | 68 s (warning) | 161 s |
| Bad release | Rollback | 12 s | 86 s |
| Memory leak | Restart | 25 s | 43 s |
| Database connection pool exhaustion | Restart | 2 s | 162 s |
| Traffic surge | Scale to 3 pods | 57 s | 98 s |
| Service outage (all pods removed) | Scale to 2 pods | 2 s | 43 s |

The memory-leak time predates a 30-second wait now applied before verification, and the connection-pool run was delayed by a cooldown bug since fixed.

Kubernetes already restarts a single crashed pod on its own. This project addresses failures it does not resolve by itself.

## Requirements

- Docker (or Podman), kind, kubectl and Helm
- Python 3.11 or later, and [uv](https://docs.astral.sh/uv/) (or pip)
- About 8 GB of free RAM for the cluster and monitoring stack
- An [OpenRouter](https://openrouter.ai) API key for AI diagnosis (optional)
- No GPU

## Setup

Run once, from the repository root. The shell scripts need Git Bash or WSL on Windows. On Fedora, set `CONTAINER_PROVIDER=podman`.

```bash
uv sync --frozen --extra dev
cp .env.example .env
./scripts/create-cluster.sh
./scripts/install-observability.sh
./scripts/build-demo-image.sh
kubectl apply -f deploy/demo-app.yaml -f deploy/servicemonitor.yaml -f deploy/storefront.yaml -f deploy/loadgen.yaml
```

## Run

**Windows**, after the cluster exists:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
```

**Linux or macOS**, one terminal each:

```bash
kubectl -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090
```

```bash
uv run uvicorn selfheal.api:app --host 127.0.0.1 --port 8080
```

```bash
uv run python -m selfheal.loop --interval 5
```

On Linux or macOS, also run `kubectl port-forward svc/storefront 8081:8000`.

Open the console at <http://127.0.0.1:8080> and the demo storefront at <http://127.0.0.1:8081>. The presentation script is in [docs/demo-runbook.md](docs/demo-runbook.md).

## Configuration

Settings live in `.env`, which Git ignores. Never commit keys. Restart the API and monitor after a change.

| Setting | Default | Purpose |
|---|---|---|
| `DRY_RUN` | `true` | Record proposed actions without changing the cluster. Set `false` for real recovery |
| `LLM_ENABLED`, `LLM_API_KEY` | off, empty | AI diagnosis |
| `LLM_MODEL` | `meta/muse-ember-1.1:free` | Any OpenAI-compatible model; set `LLM_BASE_URL` for another provider |
| `DECIDER_ENABLED` | `false` | Secondary validation, using the same key |
| `POLICY_ADMIN_TOKEN` | empty | Required to deploy, inject a fault, reset, approve an action or change the policy |
| `MONITOR_MODE` | `selfheal` | `reactive` raises alerts only |
| `GCHAT_WEBHOOK_URL` | empty | Post alerts and recovery reports to a Google Chat space |

Without a key, diagnosis uses built-in rules and the console says so. Free models have request limits.

To try diagnosis without a cluster, start the API, open <http://127.0.0.1:8080/docs> and call `POST /demo/diagnose`. It uses a synthetic incident and executes nothing.

## Safety model

| Control | Limit |
|---|---|
| Target | Only the `demo-app` Deployment in the `default` namespace |
| Actions | Restart, scale up, scale back to one pod, rollback to a recorded healthy demo image |
| Confidence for automatic action | At least 75% |
| Replicas | At most 4. Back to 1 only after five minutes of measured low load, at least 300 seconds after the last action |
| Cooldown | At least 120 seconds between actions |
| Verification | New telemetry must show recovery; a successful API call is not enough |
| Audit | Every detection, diagnosis, decision, action and policy change is logged |

An organisation can set each action to **Automatic**, **Requires approval** or **Blocked**, and tighten the limits above. It cannot loosen them. An unreadable policy file makes every action require approval.

```bash
curl http://127.0.0.1:8080/api/policy
```

`PUT /api/policy` takes `{"changed_by": "...", "policy": {...}}` with the `X-Admin-Token` header. The API is meant for `127.0.0.1` only; it has no user accounts and must not be exposed to a network.

## Experiments

### Labeled trials

Keep the monitor and Prometheus port-forward running. Memory faults also need `kubectl port-forward svc/demo-app 8000:8000`.

```bash
python -m selfheal.experiment --fault memory-leak --baseline-seconds 120 --duration 45 --recovery-seconds 180 --interval-seconds 5 --output data/telemetry-local.csv
```

Faults: `memory-leak`, `pod-crash`, `memory-pressure`, `http-5xx`, `traffic-spike`, plus `normal` as a no-injection control. A sample is labeled from the fault's start until the service has been healthy for three samples, or the trial ends.

### Comparison with reactive monitoring

1. Set `MONITOR_MODE` to `reactive` or `selfheal`, then restart the API and monitor.
2. Before each trial, run `kubectl rollout restart deployment/demo-app`, restart its port-forward and wait for a healthy service.
3. Run the same experiment command in both modes.

```bash
python -m selfheal.trial_report --input data/telemetry-local.csv --output reports/trial-comparison.json
```

`python scripts/run_reset_trial.py --fault <name>` resets the cluster, settles and checks health before a trial.

The report gives detection time, recovery time, recovery success rate and false-positive rate per fault and mode. RCA accuracy is not computed. Collect at least five trials per fault before reporting figures.

### Local trial dataset

[datasets/local-kubernetes/dec11-live-trials](datasets/local-kubernetes/dec11-live-trials/README.md) holds 317 measured Prometheus rows from 24 runs: four for each of five faults and four controls. Five runs followed a full reset; the others may carry over state.

On a single holdout of six runs (62 samples):

| Model | Precision | Recall | False-positive rate |
|---|---:|---:|---:|
| Logistic anomaly baseline | 0.571 | 0.267 | 0.188 |
| Isolation Forest | 0.200 | 0.033 | 0.125 |
| Random Forest predictor (about 15 s ahead) | 0.857 | 0.462 | 0.053 |

The predictor is scored only on the 32 test samples taken outside a fault (13 followed by one). These are exploratory figures from one small split. The models miss most faults and do not drive live recovery.

[datasets/synthetic-demo](datasets/synthetic-demo/README.md) is **simulated data** for charts and code demonstrations only. Never report it as cluster measurement.

### Public benchmarks

Raw datasets are not stored here. Sources, licenses and preparation are in [docs/datasets.md](docs/datasets.md); measured results are in [docs/experiments.md](docs/experiments.md).

```bash
python scripts/fetch_datasets.py aiopsarena --scenario single/case1
python -c 'from selfheal.dataset import prepare_aiopsarena_case; print(prepare_aiopsarena_case("data/raw/aiopsarena/single/case1/Case-1.zip", "data/processed/aiopsarena-single-case1.csv"))'
python -m selfheal.evaluation --input data/processed/aiopsarena-single-case1.csv --output reports/aiopsarena-case1.json --horizon-samples 12
```

The measured results are **weak**: on AIOpsArena, Isolation Forest and the Random Forest predictor flagged every normal test sample. These models do not drive the live system.

An earlier 22-row single trial is in [datasets/local-kubernetes/memory-leak-smoke](datasets/local-kubernetes/memory-leak-smoke/README.md).

## Limitations

- Incidents are raised by thresholds and log patterns. The trained model only warns.
- The forecast is a straight-line fit to memory use. It does not predict other failures.
- Rollback restores the previous version; it does not fix code.
- One demo service on one machine, not a multi-service application.
- No retrieval-augmented generation or incident history, Loki, OpenTelemetry or node-failure scenario.
- No matched reactive trials yet, and no reportable MTTD, MTTR, recovery rate or RCA accuracy.
- The AIOpsArena prediction figures were computed before the prediction-label fix of 11 December 2026 and not re-run since.

## Tests

```bash
uv run --extra dev pytest -q
uv run --extra dev ruff check .
```

## Project layout

| Path | Contents |
|---|---|
| `selfheal/` | Monitor, diagnosis, policy, execution, verification, API and console (`web/`) |
| `demo-app/`, `demo/releases/` | Demo service, and working and broken releases to upload |
| `deploy/`, `scripts/` | Kubernetes manifests, setup, start and dataset scripts |
| `tests/` | Test suite |
| `datasets/` | Local measured trials and clearly marked synthetic data |
| `docs/` | Runbook, [presentation brief](docs/presentation-brief.md), datasets, experiments and research notes |

Current status and next tasks: [handover.md](handover.md).
