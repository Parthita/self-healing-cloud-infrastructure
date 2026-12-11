# AI-Powered Self-Healing Cloud Infrastructure

A laptop-sized research project implementing an auditable Observe → Detect → Predict → Diagnose → Govern → Execute → Verify loop for a Kubernetes demo service.

The repository contains a local demo service, Prometheus integration, bounded fault injection, optional LLM-based structured RCA, deterministic policy-gated Kubernetes actions, an approval API and dashboard, and a reproducible benchmark workflow. Default execution is dry-run. No LLM or model receives Kubernetes credentials.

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

The API and browser-based operations console run on the host. The API reads Prometheus and the local Kubernetes context. Live detection uses telemetry thresholds, pod-log patterns, and a straight-line memory trend forecast; that forecast is not trained ML. Offline Isolation Forest and Random Forest benchmark artifacts exist, but the Random Forest is disabled live because its AIOpsArena feature schema does not match local Prometheus metrics. When configured, an OpenAI-compatible LLM receives a bounded incident packet and returns a typed proposal; deterministic rules are used when LLM mode is disabled or unavailable. The executor uses the Kubernetes Python client and can only act on the allowlisted demo Deployment, including conditional rollback to a recorded known-good image. The LLM never receives Kubernetes credentials or execution tools.

### LLM RCA walkthrough (no cluster required)

Copy `.env.example` to `.env`. To use a real model, set `LLM_ENABLED=true` and `LLM_API_KEY`. The default endpoint uses OpenRouter's OpenAI-compatible free-model route; override `LLM_BASE_URL` / `LLM_MODEL` for another provider. Open `http://127.0.0.1:8080/docs` and call `POST /demo/diagnose`. It submits a fixed, explicitly synthetic memory-pressure incident to RCA and policy and writes the decision to the audit log. The endpoint does not execute a recovery. Without an API key, it demonstrates the deterministic offline fallback and labels its source as `rules`. The free route is dynamic and provider availability can vary.

## Requirements

- Docker or Podman, kind, kubectl, and Helm
- Python 3.11+
- 8 GB free RAM recommended for the cluster + observability stack
- 2 GB free disk for the selected AIOpsArena case and processing; GAIA subsets may need more
- No GPU is needed for the classical models

On Fedora, Podman is a supported rootless alternative to Docker. Install the system packages with `sudo dnf install podman kind helm`, then install the checksum-verified Kubernetes client into the ignored `.tools/bin` directory with `./scripts/install-kubectl.sh`. Use `CONTAINER_PROVIDER=podman` for both scripts if kind does not auto-detect the runtime. The demo image script builds and loads the image into the selected kind cluster. The scripts add `.tools/bin` to their own `PATH` automatically.

## Quick start: local Kubernetes

From the repository root:

```bash
./scripts/create-cluster.sh
./scripts/install-observability.sh
./scripts/build-demo-image.sh
kubectl apply -f deploy/demo-app.yaml
kubectl apply -f deploy/servicemonitor.yaml

python -m venv .venv
source .venv/bin/activate
uv sync --frozen --extra dev
cp .env.example .env
```

If `uv` is not installed, the equivalent unlocked install is `pip install -e ".[dev]"` inside the activated virtual environment.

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

The monitor detects memory at 85% of the container limit. Its evidence-based diagnosis proposes a rollout restart. The policy requires confidence ≥0.75, permits only target demo-app in the default namespace, enforces a four-replica ceiling and a persisted 120-second cooldown, and the executor checks the target a second time. Any scaling action can only increase replicas, and the executor reads the current replica count before applying it. The dashboard displays the incident, evidence, decision, action and verification result. Low-confidence proposals appear as pending approvals and require a dashboard approval.

After reviewing the local-only endpoint and policy, set `DRY_RUN=false` in `.env` and restart the API/monitor to permit the actual Kubernetes patch. Shell actions and arbitrary targets are never allowed. Release rollback is available only when a recent deployment and known-good image are recorded; policy can require approval or block it. Verification waits for successful request traffic, reduced 5xx rate and/or lower memory; a Kubernetes API success alone is not considered recovery. The memory leak is capped below the pod limit to leave the monitor time to act.

Other bounded fault scenarios include `pod-crash`, `memory-pressure`, `http-5xx`, and `traffic-spike`. A normal-control run does not inject a fault. HTTP 5xx alone is documented as a no-action case when restart evidence is insufficient.

### Collect labeled data from our own Kubernetes experiments

Keep the API, monitor and both port-forwards running. The runner collects baseline, injected-fault and post-fault telemetry under one unique experiment ID. It labels samples from the injector's recorded start until the service is healthy again (three samples in a row) or the trial ends; if telemetry never turns unhealthy, only the injection interval is labeled. It does not create synthetic metric values or infer labels from model predictions.

Start with a dry-run smoke trial:

```bash
export PATH="$PWD/.tools/bin:$PATH"
source .venv/bin/activate
python -m selfheal.experiment --fault memory-leak --baseline-seconds 120 --duration 45 --recovery-seconds 180 --interval-seconds 5 --output data/telemetry-local.csv
```

The run takes about six minutes. Inspect `data/ground_truth.jsonl`, `data/telemetry-local.csv`, and `data/audit.jsonl`. The first dry-run verifies that the fault is detected and a permitted action is proposed without modifying Kubernetes. After reviewing that behavior, set `DRY_RUN=false`, restart the API and monitor, and repeat the trial to measure actual restart and independent recovery verification. Keep the policy limits enabled.

Collect at least five independent trials per scenario, each with its own generated experiment ID. Use `memory-leak` for the restart recovery path, `pod-crash` and `memory-pressure` as additional infrastructure faults, and `http-5xx` as a useful no-recovery control. Keep public benchmark results separate from these local trials. Evaluate the local CSV with the group-aware split so samples from one trial cannot appear in both training and test sets:

```bash
python -m selfheal.evaluation --input data/telemetry-local.csv --output reports/local-kubernetes.json --horizon-samples 36
```

At a measured five-second sampling cadence, 36 samples is approximately a three-minute prediction horizon. Use the cadence reported from the collected timestamps when interpreting this horizon. Only report recovery time and success after the live trials have actually run and the verifier records their outcomes.

### Live backend smoke result (2026-12-10)

One local kind memory-leak smoke trial collected 22 samples: 4 normal and 18 fault-labeled samples. The injector stopped after its configured memory cap returned HTTP 429, so the actual fault interval was about 16 seconds, not the planned 45 seconds. Working-set memory rose from about 39 MiB to 241 MiB. The monitor detected it at the configured 85% threshold and proposed an allowlisted restart; the policy permitted it. A live rollout restart reduced memory to about 39 MiB. Independent verification then confirmed 2xx traffic at about 0.51 requests/second and a zero 5xx rate. The first verifier attempt reported unresolved because Prometheus omitted an empty 5xx series; that was fixed, and a correlated verification retry recorded `healthy` in the audit log.

This is one smoke trial, not a statistically meaningful model evaluation. A live synthetic OpenRouter `openrouter/free` RCA request returned a schema-valid, evidence-grounded proposal (`action=none`, confidence 0.90); policy therefore executed nothing. An initial request fell back after validation, and a retry succeeded. This verifies the integration path, not RCA accuracy.

A second published [local trial set](datasets/local-kubernetes/dec11-live-trials/README.md) contains 317 measured Prometheus rows across 24 runs: four runs for each of five injected faults and four no-injection controls. Five trials record a reset, settle, and healthy pretrial metrics. The grouped logistic, Isolation Forest, and Random Forest results remain exploratory; one fixed holdout and possible carryover from earlier runs limit conclusions. These models do not drive live recovery. A separate memory-leak audit excerpt documents LLM diagnosis → independent review → policy approval → restart → healthy verification. Do not report production accuracy, repeated-run recovery rates, MTTD/MTTR, or a reactive comparison: no matched reactive trial is complete.

### Compare against the reactive baseline

`MONITOR_MODE=reactive` runs the monitor as an alert-only baseline: same thresholds, but no prediction, diagnosis or action, and approvals are refused. For each arm:

1. Set `MONITOR_MODE` (`reactive` or `selfheal`) in `.env`, then restart the API and monitor. For real recovery in the `selfheal` arm, also set `DRY_RUN=false`.
2. Before every trial, reset the service and wait for it to be healthy, because a leak the baseline never fixed stays in the process: `kubectl rollout restart deployment/demo-app`, then restart the service port-forward. Allow at least two minutes after the last recovery action so the cooldown has expired.
3. Run `python -m selfheal.experiment` as above. Use the same fault, durations and output file in both arms.

Then build the comparison:

```bash
python -m selfheal.trial_report --input data/telemetry-local.csv --output reports/trial-comparison.json
```

It reports, per fault and mode, detection time from fault start, recovery time from detection, recovery success rate and the share of pre-fault monitor cycles that alerted. Recovery means three consecutive healthy telemetry samples, judged the same way in both modes. Trials are excluded, with a reason, if the monitor was not running, modes were mixed, or the service was unhealthy before the fault.

Both arms use the same threshold detector until a compatible local model exists, so do not expect a detection-time difference from it. In the baseline, recovery happens only if Kubernetes or a person fixes the service during the trial; if a person does, state the response procedure with the results. RCA accuracy is not computed.

## Web console and policy gate

With the API running, open <http://127.0.0.1:8080> for the live incident view, demo controls, policy gate and audit trail. Changing the policy or approving an action needs `POLICY_ADMIN_TOKEN` from `.env`. See [docs/demo-runbook.md](docs/demo-runbook.md). The Streamlit page in `dashboard/` is the older view.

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

The public datasets are not stored in this repository; the acquisition commands fetch them from their official sources. AIOpsArena single/case1 was used for offline anomaly/failure evaluation and is the source for local saved model artifacts. GAIA metric_detection was used only for a separate point-anomaly experiment. Neither benchmark model is active in the live Kubernetes loop because its feature schema does not match live Prometheus metrics. The small project-generated Kubernetes smoke dataset is shared under `datasets/local-kubernetes/`.

GAIA companion metrics, forecast, logs or selected MicroSS subsets can be fetched separately. AIOps Challenge 2020 has a non-commercial-use gate and is not mixed into AIOpsArena data. The datasets have different systems, schemas, licensing and native sampling rates, so cross-source row-wise joins or random row splits are invalid.

To train final artifacts after the leakage-aware evaluation:

```bash
python -m selfheal.train --input data/processed/aiopsarena-single-case1.csv --horizon-samples 12
python -m selfheal.detect --input data/processed/aiopsarena-single-case1.csv
```

Do not treat the single-case benchmark model as calibrated for the live demo. The live predictive score stays unavailable unless the model feature schema matches; train it on labeled telemetry collected from independent local experiment runs.

## Research method and limitations

- Detection compares a supervised logistic baseline and Isolation Forest fitted only on normal training data.
- The public AIOpsArena run evaluates Random Forest for a 12-sample future-fault target at that case's observed 15-second cadence. The local kind report separately uses three samples at about five seconds.
- The single public case uses a purged chronological holdout because there are no independent run IDs. This is within-case evidence only, not cross-run validation.
- The report includes precision, recall, F1, PR-AUC, false positive rate, false alarms per hour, observed sampling frequency and split metadata. Timing/recovery metrics require real wall-clock experiment records.
- The measured false-alarm rates are high. These models are research baselines, not safe autonomous triggers. Recovery remains controlled by the explicit policy and confidence threshold.
- AIOpsArena README describes a general 60-second metric cadence, while this case is actually 15 seconds; preserve cadence from each case.
- GAIA metric_detection was evaluated separately as a point-anomaly benchmark; it is not Kubernetes failure-prediction data. AIOps Challenge 2020 was not downloaded/evaluated. See `docs/datasets.md` and `docs/experiments.md` for exact status and reuse notes.
- The local kind collection now includes repeated memory leak, memory pressure, HTTP 5xx and pod-crash trials. A recorded memory-leak run completed LLM diagnosis, independent review, policy-gated restart and healthy verification. There is not yet a matched reactive baseline, and the trained ML models do not drive live recovery. Loki/OpenTelemetry and node-failure experiments remain future work; bad-release rollback and a live LLM call were rehearsed separately.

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
- `docs/`: contracts, dataset assessment, experiment results, [presentation brief](docs/presentation-brief.md), and demonstration notes
