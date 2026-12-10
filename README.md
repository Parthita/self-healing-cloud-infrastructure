# AI-Powered Self-Healing Cloud Infrastructure

A laptop-first research prototype for predictive failure detection and policy-governed Kubernetes recovery.

## Current scope

This repository is a **starter implementation**, not a claim that the full research system is already operational. It includes:
- a FastAPI demo service with health, metrics, and controlled failure endpoints;
- a Prometheus scrape configuration and a `kind` cluster bootstrap;
- repeatable fault-injection commands with a ground-truth JSONL ledger;
- Prometheus sampling into labeled CSV;
- Isolation Forest training/scoring and a Random Forest next-window failure classifier;
- a structured RCA interface with a deterministic mock provider by default;
- a deterministic policy gate and Kubernetes executor with dry-run as the default;
- JSONL audit events and a small Streamlit audit viewer.

The first milestone deliberately uses **one service and one fault scenario**. Add more scenarios only after the end-to-end path works.

## Safety model

The LLM is advisory only. It cannot call Kubernetes. Only `policy.py` can authorize an action, and only `executor.py` applies it. The executor defaults to dry-run. Do not expose the demo failure endpoints outside a local development cluster.

## Prerequisites

- Linux/macOS/Windows with Docker
- `kind`, `kubectl`, Helm
- Python 3.11+
- Optional: `hey` or `locust` for load generation

For a laptop with 16 GB RAM, start with kind + one demo deployment + Prometheus. Avoid deploying the full Online Boutique initially; its resource footprint is unnecessary for validating the control loop.

## Quick start

```bash
# 1. Create a local cluster
./scripts/create-cluster.sh

# 2. Install Prometheus + Grafana
./scripts/install-observability.sh

# 3. Build and load the demo image
docker build -t selfheal-demo:0.1 ./demo-app
kind load docker-image selfheal-demo:0.1 --name selfheal

# 4. Deploy
kubectl apply -f deploy/demo-app.yaml
kubectl apply -f deploy/servicemonitor.yaml

# 5. Install Python dependencies and configure
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

# 6. Port-forward Prometheus in another terminal
kubectl -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090

# 7. Start sampling
python -m selfheal.collector --duration 300 --interval 5 --label normal

# 8. Inject a controlled memory-pressure event in another terminal
python -m selfheal.faults memory-pressure --duration 60

# 9. Train models on collected data
python -m selfheal.train --input data/telemetry.csv

# 10. Score the latest telemetry snapshot
python -m selfheal.detect --input data/telemetry.csv

# 11. Launch the audit viewer
streamlit run dashboard/app.py
```

The demo app exposes:
- `/health`
- `/metrics`
- `/work?iterations=...` for CPU load
- `/debug/allocate?mb=...&seconds=...` for a bounded memory allocation

The memory endpoint is intentionally capped. Do not remove the cap or run it against a non-local service.

## Data and labels

The collector writes timestamped metric rows. Fault labels are taken from the `--label` argument and are not inferred. For useful supervised labels, collect continuous runs with a known experiment schedule and use `selfheal.dataset.label_future_failures` to create a target based on a future time horizon. Keep experiment IDs in the ground-truth ledger.

## Important limitations to address during the project

1. Prometheus metric names and labels depend on the deployed chart and instrumentation. Validate queries in Prometheus before trusting the collector.
2. A pod deletion is a Kubernetes control-plane event, not necessarily a service-level failure; measure restart count and availability separately.
3. Synthetic faults can produce data leakage. Split train/test by experiment run, not by random rows.
4. A model score is not proof of causality. RCA evidence must cite observed signals and timestamps.
5. Verification should compare a pre-action baseline with a post-action window and time out to `unresolved`; never mark success merely because an action API call returned 200.
6. Start with dry-run recovery. Enable real actions only after testing RBAC, cooldowns, idempotency, and rollback behavior.

## Repository map

```text
.
├── dashboard/
├── demo-app/
├── deploy/
├── docs/
├── scripts/
├── selfheal/
├── tests/
└── pyproject.toml
```

## Suggested team split

- Member 1: cluster, demo workload, telemetry, fault injection
- Member 2: dataset pipeline, feature engineering, ML evaluation
- Member 3: RCA context builder, structured LLM adapter, policy engine
- Member 4: Kubernetes executor, verification, audit dashboard, integration tests

All members should agree on the incident/action JSON contracts in `docs/contracts.md` before parallel implementation.
