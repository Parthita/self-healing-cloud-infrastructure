# AI-Powered Self-Healing Cloud Infrastructure

A laptop-sized research project implementing an auditable Observe → Detect → Predict → Diagnose → Govern → Execute → Verify loop for a Kubernetes demo service.

The repository contains a local demo service, Prometheus integration, a bounded memory leak fault, policy-gated Kubernetes actions, an approval API and dashboard, and a reproducible benchmark workflow. Default execution is dry-run. No LLM or model receives Kubernetes credentials.

## Architecture

```mermaid
flowchart LR
  A[Demo app + Kubernetes] -->|Prometheus metrics| B[Observer]
  B --> C[Threshold detector + optional trained predictor]
  C --> D[Evidence-based diagnosis]
  D --> E[Policy: target, confidence, cooldown, limits]
  E -->|blocked / approval needed| F[Audit + dashboard]
  E -->|allowed| G[Bounded Kubernetes executor]
  G --> H[Independent post-action telemetry verifier]
  H --> F
```

The API and Streamlit dashboard run on the host. The API reads Prometheus and the local Kubernetes context. The executor uses the Kubernetes Python client and can only patch the allowlisted demo Deployment. The diagnosis is deterministic and evidence-based; an LLM adapter can be added later without giving it tools or credentials.

## Requirements

- Docker, kind, kubectl, and Helm
- Python 3.11+
- 8 GB free RAM recommended for the cluster + observability stack
- 2 GB free disk for the selected AIOpsArena case and processing; GAIA subsets may need more
- No GPU is needed for the classical models

## Quick start: local Kubernetes

From the repository root:

```bash
./scripts/create-cluster.sh
./scripts/install-observability.sh
docker build -t selfheal-demo:0.1 ./demo-app
kind load docker-image selfheal-demo:0.1 --name selfheal
kubectl apply -f deploy/demo-app.yaml
kubectl apply -f deploy/servicemonitor.yaml

python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Port-forward Prometheus and the service in separate terminals:

```bash
kubectl -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090
kubectl port-forward svc/demo-app 8000:8000
```

Start the control API, dashboard, and monitor in separate terminals:

```bash
uvicorn selfheal.api:app --host 127.0.0.1 --port 8080
streamlit run dashboard/app.py
python -m selfheal.loop --interval 10
```

The monitor reads live metrics and audits every observation. Run one cycle from the dashboard’s Infrastructure health tab or with `python -m selfheal.loop --once`. Keep `DRY_RUN=true` for the first pass: the audit records the proposed operation while Kubernetes remains unchanged.

### Demonstrate an approved recovery

The demo has one replica and a 256 MiB memory limit. With the service port-forward active, inject a capped 24 MiB-at-a-time memory leak:

```bash
python -m selfheal.faults memory-leak --duration 45
```

The monitor detects memory at 90% of the container limit. Its evidence-based diagnosis proposes a rollout restart. The policy requires confidence ≥0.75, permits only target demo-app in the default namespace, enforces a four-replica ceiling and a persisted 120-second cooldown, and the executor checks the target a second time. Any scaling action can only increase replicas, and the executor reads the current replica count before applying it. The dashboard displays the incident, evidence, decision, action and verification result. Low-confidence proposals appear as pending approvals and require a dashboard approval.

After reviewing the local-only endpoint and policy, set `DRY_RUN=false` in `.env` and restart the API/monitor to permit the actual Kubernetes patch. The policy does not allow shell actions, arbitrary resource targets or rollback. Verification waits for successful request traffic, reduced 5xx rate and/or lower memory; a Kubernetes API success alone is not considered recovery. The memory leak is capped below the pod limit to leave the monitor time to act.

Other bounded fault scenarios are `pod-crash`, `memory-pressure`, and `http-5xx`. HTTP 5xx alone deliberately produces a no-action diagnosis because a restart is not justified by that evidence.

## Dataset acquisition and experiment

Research source assessment, licenses, limitations and preprocessing details: [docs/datasets.md](docs/datasets.md).

Fetch one AIOpsArena case (126 MB compressed), which verifies its Git LFS SHA-256 and resumes partial downloads:

```bash
python scripts/fetch_datasets.py aiopsarena --scenario single/case1
python -c 'from selfheal.dataset import prepare_aiopsarena_case; print(prepare_aiopsarena_case("data/raw/aiopsarena/single/case1/Case-1.zip", "data/processed/aiopsarena-single-case1.csv"))'
python -m selfheal.evaluation --input data/processed/aiopsarena-single-case1.csv --output reports/aiopsarena-case1.json --horizon-samples 12
```

The selected case contains 27 metric CSVs, three ground-truth intervals, and 2,241 time rows. Its measured cadence is 15 seconds. The bundle also contains large trace and log files; the processor reads only metric CSV members from the ZIP. See [docs/experiments.md](docs/experiments.md) for the actually measured holdout results.

GAIA is a separate labeled anomaly-detection benchmark. The default acquisition fetches only its 12.8 MB metric_detection archive; a streaming converter and source-file grouped holdout are documented in [docs/datasets.md](docs/datasets.md). Its actual group-held-out results are in [docs/experiments.md](docs/experiments.md). It is not combined with AIOpsArena.

GAIA companion metrics, forecast, logs or selected MicroSS subsets can be fetched separately. AIOps Challenge 2020 has a non-commercial-use gate and is not mixed into AIOpsArena data. The datasets have different systems, schemas, licensing and native sampling rates, so cross-source row-wise joins or random row splits are invalid.

To train final artifacts after the leakage-aware evaluation:

```bash
python -m selfheal.train --input data/processed/aiopsarena-single-case1.csv --horizon-samples 12
python -m selfheal.detect --input data/processed/aiopsarena-single-case1.csv
```

Do not treat the single-case benchmark model as calibrated for the live demo. The live predictive score stays unavailable unless the model feature schema matches; train it on labeled telemetry collected from independent local experiment runs.

## Research method and limitations

- Detection compares a supervised logistic baseline and Isolation Forest fitted only on normal training data.
- Prediction uses Random Forest for a three-minute (12 × 15-second) future-fault target.
- The single public case uses a purged chronological holdout because there are no independent run IDs. This is within-case evidence only, not cross-run validation.
- The report includes precision, recall, F1, PR-AUC, false positive rate, false alarms per hour, observed sampling frequency and split metadata. Timing/recovery metrics require real wall-clock experiment records.
- The measured false-alarm rates are high. These models are research baselines, not safe autonomous triggers. Recovery remains controlled by the explicit policy and confidence threshold.
- AIOpsArena README describes a general 60-second metric cadence, while this case is actually 15 seconds; preserve cadence from each case.
- GAIA and AIOps Challenge are not claimed as evaluated until their format-specific preparation and separate experiments are run.
- Full multi-run Kubernetes fault injection and actual restart verification could not be run in this workspace because Docker, kind, kubectl and Helm are unavailable. The deployment and fault workflows are provided for a host with those tools.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

## Project map

- `selfheal/`: collection, dataset preparation, feature engineering, evaluation, training, diagnosis, policy, execution, API and verification
- `demo-app/` and `deploy/`: bounded test service, Kubernetes manifests and local cluster configuration
- `dashboard/`: Streamlit incident, health, approval and results viewer
- `scripts/`: cluster bootstrap and dataset acquisition
- `docs/`: contracts, dataset assessment, experiment results and demonstration notes
