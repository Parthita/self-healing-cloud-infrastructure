# AI-Powered Self-Healing Cloud Infrastructure

## Research synopsis

This project prototypes a Kubernetes operations loop that observes service and cluster telemetry, detects failure signals, estimates near-term risk when a compatible predictor is available, diagnoses an incident, proposes a recovery, checks it against deterministic policy, executes only an allowlisted action, and verifies the result from independent telemetry. The LLM is an evidence-bounded diagnosis and planning component; it has no Kubernetes credentials or execution tools. The policy engine and typed Kubernetes executor remain authoritative.

### Research question

Can a small, laptop-hosted AIOps prototype combine telemetry-based failure signals and LLM-assisted root-cause proposals with deterministic policy checks to perform a bounded Kubernetes recovery and verify the outcome?

### Eight-stage design

| Stage | Prototype implementation |
|---|---|
| Observe | Prometheus queries for CPU, memory, pod restarts, request rate, 5xx rate, and p95 latency; best-effort bounded pod-log tail |
| Detect | Deterministic resource/error thresholds, with Isolation Forest available for offline evaluation |
| Predict | Random Forest training/evaluation workflow; live score stays unavailable without a compatible, locally trained feature schema |
| Diagnose | OpenAI-compatible LLM with JSON Schema output, exact-evidence validation, and a deterministic offline fallback |
| Plan | LLM may propose only `restart`, `scale`, `rollback`, or `none`; rollback remains blocked |
| Govern | Target/action allowlist, confidence threshold, replica limit, persistent cooldown, and human approval path |
| Execute | Kubernetes Python client patches only the `demo-app` Deployment; dry-run is the default |
| Verify | Post-action Prometheus checks for successful traffic, 5xx rate, and memory recovery; every decision is audit logged |

## Implementation and reproducibility

The API, monitor, Streamlit dashboard, local demo service, Prometheus stack, fault injector, experiment collector, dataset adapters, evaluation code, policy engine, executor, and audit log run on one laptop. No separate application server is required. For a fast backend walkthrough, start the local cluster as described in the main [README](../README.md), then open `http://127.0.0.1:8080/docs` and call `POST /demo/diagnose`. The endpoint uses a clearly marked synthetic packet and never executes an action. A live OpenRouter `openrouter/free` request returned a schema-valid proposal citing exact supplied evidence (`action=none`, confidence 0.90); policy did not execute anything. One initial response failed validation and triggered the deterministic fallback, while a retry succeeded. Treat this as integration verification, not measured RCA accuracy.

The generated dataset is [published in this repository](../datasets/local-kubernetes/memory-leak-smoke/README.md). It contains only local Prometheus observations from the bounded memory-leak scenario; public benchmark rows are kept separate. Re-run experiments with `python -m selfheal.experiment --fault memory-leak ...`; each run receives a unique ID and ground truth is timestamped by the injector.

## Measured local result

The local kind smoke trial used a five-second collection interval. It recorded 22 samples: 4 normal and 18 labeled `memory-leak` (4 during injection, 14 afterwards while memory stayed high). The observed median sampling interval was 5.039 seconds. The injector had a planned duration of 45 seconds but stopped after 16.18 seconds when its configured memory cap returned HTTP 429. Working-set memory ranged from 38,883,328 to 240,947,200 bytes.

The monitor detected a later sustained high-memory state and proposed a `demo-app` restart with confidence 0.82. Deterministic policy allowed that action. The live rollout replaced the pod, and working-set memory subsequently measured 39,387,136 bytes. A correlated verification retry recorded `healthy`, with 0.509 successful requests/second and zero 5xx. The initial verifier treated an absent 5xx series as missing evidence; the verifier was corrected to interpret that absent series as zero and the retry succeeded.

This is one operational smoke trial. It does not support reliable model training, statistical significance, a production prediction claim, MTTD/MTTR, or a comparison against a reactive baseline. The public benchmark workflows are documented separately in [experiments.md](experiments.md); their measured thresholds also have high false-alarm rates.

## Safety and model governance

- The LLM receives only a bounded packet of metrics, anomaly reasons, and at most 20 log lines.
- The response must match a strict schema; evidence strings must exactly match supplied facts.
- Invalid, unavailable, or unsupported model responses fall back to deterministic rules; one initial live response exercised this fallback before a valid retry.
- The LLM cannot call tools or access the cluster. A deterministic policy validates its proposal.
- Autonomous recovery is restricted to the allowlisted demo Deployment, with a 120-second minimum cooldown; scale-up is capped at four replicas and scale-down/rollback are disabled.
- `DRY_RUN=true` is the default. A Kubernetes API success alone is not considered recovery.
- Keep API keys in the ignored `.env`; never commit them or place them in `.env.example`.

## Remaining research work

1. Collect repeated independent trials across memory leak, pod crash, memory pressure, and an HTTP 5xx negative control.
2. Train and evaluate the live anomaly and prediction models on enough locally generated runs with group-aware splits.
3. Run a reactive-monitoring baseline and report measured false positives, detection delay, recovery time, and recovery success.
4. Add Loki/OpenTelemetry only if the team can collect and evaluate them; they are not part of the current measured demo.
5. Evaluate multiple LLM proposals against injector ground truth before reporting RCA accuracy.

## Selected references

- Liu, F. T., Ting, K. M., and Zhou, Z.-H. “Isolation Forest.” IEEE ICDM, 2008.
- Chen et al. “AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds.” arXiv:2501.06706, 2025.
- Ahmed et al. “Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models.” arXiv:2301.03797, 2023.
- Wang et al. “RCAgent: Cloud Root Cause Analysis by Autonomous Agents with Tool-Augmented Large Language Models.” arXiv:2310.16340, 2023.
- Shetty et al. “Building AI Agents for Autonomous Clouds: Challenges and Design Principles.” arXiv:2407.12165, 2024.
