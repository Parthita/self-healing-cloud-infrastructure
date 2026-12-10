# Project handoff: self-healing cloud infrastructure

## Goal and priority

Continue from the existing repository at `https://github.com/Parthita/self-healing-cloud-infrastructure`; do not create a duplicate repository. The handoff commit is already pushed to `main`.

**Current handoff status:** the local Kubernetes recovery smoke demo, free-route LLM integration check, two public-dataset offline experiments, research report, and one shareable generated dataset are complete. The live controller still uses deterministic telemetry rules because the offline benchmark models do not match its live feature schema. The Streamlit dashboard exists; visual polish and additional scenario coverage remain.

## Current verified state

- Fedora host packages are now installed and visible: Podman, Docker-compatible CLI, kind, Helm. Use `CONTAINER_PROVIDER=podman` explicitly because the scripts otherwise prefer Docker when both commands exist.
- Kubernetes client v1.37.4 is installed in the ignored local path `.tools/bin/kubectl`; export that directory into `PATH` in every terminal that invokes `kubectl`.
- Python environment exists at `.venv`; dependencies are locked in `uv.lock`.
- The local `kind-selfheal` cluster and kube-prometheus-stack are running. The demo app is deployed and scraping live metrics.
- One live memory-leak trial collected 22 samples (4 normal, 18 fault); the injector stopped at its safe memory cap after about 16 seconds. A policy-approved restart reduced memory from about 241 MiB to 39 MiB. Independent verification recorded healthy 2xx traffic and zero 5xx in `data/audit.jsonl`.
- Raw local evidence is in ignored `data/telemetry-live-smoke.csv`, `data/ground_truth.jsonl`, and `data/audit.jsonl`; it is not pushed to Git.
- Latest code verification: Ruff passed and **34 tests passed**. Rerun checks after any further edits.
- Public benchmark reports exist in `reports/aiopsarena-case1.json` and `reports/gaia-metric-detection.json`; measured results are poor at the tested thresholds. The reports and preprocessing/evaluation code are committed.
- The host has an NVIDIA GPU, but the current classical scikit-learn models do not need it. Do not disable Secure Boot for this project.
- The handoff is committed and pushed to GitHub `main`; the curated local smoke dataset is included. Raw downloaded benchmark files, prepared benchmark CSVs, and trained model binaries remain local/ignored.

## What is done, what remains, and what to do next

### Done

- Implemented the laptop-run Kubernetes demo, Prometheus collection, bounded fault injection, policy-gated recovery, audit log, verifier, API, and Streamlit dashboard.
- Demonstrated one live memory-leak trial and verified a policy-approved rollout restart. Published its 22-row telemetry and ground-truth interval under `datasets/local-kubernetes/memory-leak-smoke/`.
- Implemented structured LLM RCA and verified a live OpenRouter free-route synthetic diagnosis. The successful response cited packet evidence and chose `action=none`; the demo endpoint does not execute an action.
- Downloaded and separately evaluated AIOpsArena single/case1 and GAIA Companion metric_detection. Their dataset descriptions, preprocessing, measured metrics, and reproduction commands are in `docs/datasets.md` and `docs/experiments.md`; result JSON is committed under `reports/`.
- AIOpsArena is the source recorded in `models/schema.json` for local Isolation Forest and Random Forest artifacts. The local `.joblib` files are ignored and were not pushed. GAIA was used for a separate point-anomaly evaluation only; it did not train the failure predictor.

### Remaining

- Benchmark metrics are weak. AIOpsArena uses one case and has very high false alarms at the evaluated thresholds; GAIA point anomalies are not Kubernetes failures. Neither benchmark validates safe live recovery.
- The saved public-benchmark models do not match the demo cluster's Prometheus feature schema, so the live control loop does not load/use them. The working live signal path is deterministic rules plus governed policy.
- Only one local memory-leak trial exists, with 18 fault-labeled and only four normal samples. Collect repeated independent runs and more fault scenarios before training a meaningful live model or reporting MTTD/MTTR/baseline results.
- Loki/OpenTelemetry, bad-deployment/node faults, and a polished dashboard/demo narrative remain future work. The existing Streamlit dashboard is functional but basic.

### Next steps for the teammate

1. Read `README.md`, this handoff, then `docs/project-research-handoff.md` and `docs/experiments.md`.
2. Clone the repository and follow the README to start the cluster and dashboard. Copy `.env.example` to `.env` and use your own provider key if you want live LLM RCA; do not ask for or reuse a key pasted in chat.
3. Reproduce public-data results using the commands in `docs/datasets.md`. Downloads are intentionally not committed: AIOpsArena's selected archive is 126 MB and its repository does not state a license; GAIA's source contains conflicting license statements. Use the official download sources and do not rehost raw benchmark archives until rights are clarified.
4. For the project-owned dataset, use the already published smoke CSV for inspection. Generate more local trials with `python -m selfheal.experiment`, preserving unique experiment IDs and ground-truth intervals.
5. Train/evaluate only after collecting enough independent live runs with compatible features. Keep public-benchmark results separate from local Kubernetes results and retain group-aware splits.
6. Before presenting, show the synthetic LLM diagnosis, one real recovery audit trail, the published dataset, the benchmark results and their limitations, then list repeated trials/live prediction as next work.

## Important gaps: be truthful in the presentation

- **LLM RCA is implemented and has now completed a successful live OpenRouter free-route request.** It uses an OpenAI-compatible Chat Completions endpoint, strict JSON response schema, bounded metrics/anomaly/log context, exact-evidence validation, and an offline deterministic fallback. Defaults are OpenRouter `https://openrouter.ai/api/v1` / `openrouter/free`; configure `LLM_ENABLED=true` and `LLM_API_KEY` in ignored `.env`. Do not paste keys into chat or commit them. `POST /demo/diagnose` exercises diagnosis and policy without Kubernetes or executing an action.
- **The live predictor is not calibrated for this demo service.** Benchmark models were evaluated offline; the live score is unavailable unless compatible features and local training data exist.
- A live synthetic RCA request returned a schema-valid `openrouter/free` proposal with exact packet evidence; it recommended `action=none` at confidence 0.90 and policy performed no action. One initial request fell back after response validation failed, then a retry succeeded. This verifies the integration path, not RCA accuracy. Do not claim calibrated local model scores, MTTD/MTTR, or baseline comparison from this single smoke trial.
- The successful memory-leak run is a single trial with only four normal samples; this is not enough to train/evaluate a meaningful local predictor or claim repeatability. More independent trials are still required.
- Current collection covers Prometheus metrics and attaches a bounded tail of demo pod logs. Loki/OpenTelemetry traces, multi-service Online Boutique, bad deployment and node fault injection are not implemented. Available local fault scenarios are memory leak, pod crash, memory pressure, and HTTP 5xx.
- The policy and executor are intentionally bounded. Keep dry-run as the first pass, retain allowlists/cooldowns/audit, and never give an LLM Kubernetes credentials or execution tools.

## Start the local demo

From the repository root:

```bash
cd /home/rick/self-healing-cloud-infra
export PATH="$PWD/.tools/bin:$PATH"
source .venv/bin/activate
uv sync --frozen --extra dev

CONTAINER_PROVIDER=podman ./scripts/create-cluster.sh
./scripts/install-observability.sh
CONTAINER_PROVIDER=podman ./scripts/build-demo-image.sh
kubectl apply -f deploy/demo-app.yaml
kubectl apply -f deploy/servicemonitor.yaml
kubectl -n monitoring get pods -w
```

Wait for the monitoring and demo pods to become ready. Stop the watch with Ctrl-C. If cluster creation fails, inspect `podman info` and the `kind create cluster` error before changing system configuration. Do not disable Secure Boot.

Use separate terminals for each long-running command; export the client path in each terminal:

```bash
export PATH="/home/rick/self-healing-cloud-infra/.tools/bin:$PATH"
kubectl -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090
```

```bash
export PATH="/home/rick/self-healing-cloud-infra/.tools/bin:$PATH"
kubectl port-forward svc/demo-app 8000:8000
```

Start the host processes in three more terminals (activate `.venv` first):

```bash
uvicorn selfheal.api:app --host 127.0.0.1 --port 8080
```

```bash
streamlit run dashboard/app.py
```

```bash
python -m selfheal.loop --interval 10
```

For a cluster-free backend walkthrough, open `http://127.0.0.1:8080/docs` and call `POST /demo/diagnose`. With LLM configured this sends a synthetic evidence packet to the provider and records the model proposal plus policy decision. Without provider credentials it demonstrates the deterministic fallback. The endpoint never executes a recovery.

Open the Streamlit page and verify infrastructure health before injecting anything.

## Demo sequence: dry-run, then actual recovery

The default is `DRY_RUN=true`. First run one labeled memory-leak trial:

```bash
python -m selfheal.experiment \
  --fault memory-leak \
  --baseline-seconds 120 \
  --duration 45 \
  --recovery-seconds 180 \
  --interval-seconds 5 \
  --output data/telemetry-local.csv
```

This takes about six minutes. Confirm the trial ID, timestamped fault interval, telemetry labels, and proposed action in `data/ground_truth.jsonl`, `data/telemetry-local.csv`, and `data/audit.jsonl`. The fault window label comes from recorded injection timestamps, not model output. In dry-run, Kubernetes must remain unchanged.

For the real recovery demonstration, edit `.env` so it contains `DRY_RUN=false`, then restart the API and monitor processes. Run the same experiment command again. Confirm all of the following before claiming success:

1. The incident and evidence appear in the dashboard/audit.
2. Policy permits only the allowlisted demo Deployment action.
3. The executor performs the Kubernetes action.
4. The verifier records post-action recovery evidence; a successful Kubernetes API response alone is insufficient.

If any item fails, keep the actual result and explain the issue; do not fabricate a successful run. The cooldown is at least 120 seconds.

## Local data and research runs

Once the live smoke trial works, run repeated trials with new generated IDs. For a limited presentation, prioritize:

- `memory-leak`: primary live restart/recovery demonstration.
- `pod-crash`: infrastructure failure scenario.
- `http-5xx`: negative control; this should not justify a restart by itself.
- `memory-pressure`: optional additional scenario if time and cluster stability allow.

For a credible small evaluation, target at least five independent trials per chosen scenario. Each default trial has 120 seconds baseline + 45 seconds fault + 180 seconds recovery. Do not mix local trials with public benchmark CSVs. Evaluate only after collecting multiple distinct trial IDs:

```bash
python -m selfheal.evaluation \
  --input data/telemetry-local.csv \
  --output reports/local-kubernetes.json \
  --horizon-samples 36
```

At a measured five-second cadence, 36 samples is approximately a three-minute prediction horizon; use the actual measured cadence in the report. Inspect split metadata and metrics. Do not use local test trials to claim a live model is production-calibrated.

## Required closeout

- Run `pytest -q` and `ruff check .` after any changes. Latest recorded result: 34 tests passed; Ruff passed.
- Update README/docs only with commands that were actually run and results that were actually measured.
- Remaining work is multi-run local training/evaluation, additional fault scenarios, reactive baseline, and Loki/traces if time allows. LLM provider integration has been live-checked once; the first request fell back after validation, while retry succeeded.
- Check `git status --short` and `git diff --check`. The user explicitly requested a handoff-ready commit and push, including the curated local dataset. Publish source, docs, tests, and `datasets/local-kubernetes/memory-leak-smoke/`; do not publish `.env`, raw `data/` logs, credentials, or generated benchmark downloads.
- Report a concise status: cluster state, dry-run result, live recovery result, trial count, files produced, tests, and what remains incomplete. The Podman image workflow now exports a portable image archive directly into each kind node because kind's experimental rootless image loader cannot inspect the local tags.
