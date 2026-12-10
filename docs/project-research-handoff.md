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
| Predict | A bounded straight-line forecast of memory growth over the last two minutes; this is a rule-based trend estimate, not trained ML. The optional Random Forest is unavailable in the live run because its saved AIOpsArena feature schema does not match local Prometheus metrics. |
| Diagnose | OpenAI-compatible LLM with JSON Schema output, exact-evidence validation, and a deterministic offline fallback |
| Plan | LLM may propose only `restart`, `scale`, `rollback`, or `none`; release rollback is available only when a recent release and recorded known-good image exist |
| Govern | Target/action allowlist, confidence threshold, replica limit, persistent cooldown, and human approval path |
| Execute | Kubernetes Python client acts only on the `demo-app` Deployment. Recovery actions include restart, bounded scale-up, and conditional rollback to a recorded known-good image; dry-run remains the default. |
| Verify | Post-action Prometheus checks for successful traffic, 5xx rate, and memory recovery; every decision is audit logged |

## Implementation and reproducibility

The API, monitor, browser-based operations console, local demo service, Prometheus stack, fault injector, experiment collector, dataset adapters, evaluation code, policy engine, executor, and audit log run on one laptop. No separate application server is required. For a fast backend walkthrough, start the local cluster as described in the main [README](../README.md), then open `http://127.0.0.1:8080`. The console includes release upload, incident view, audit history, scenarios, and organisation policy. A live OpenRouter `openrouter/free` request returned a schema-valid proposal citing exact supplied evidence (`action=none`, confidence 0.90); policy did not execute anything. One initial response failed validation and triggered the deterministic fallback, while a retry succeeded. Treat this as integration verification, not measured RCA accuracy.

The generated dataset is [published in this repository](../datasets/local-kubernetes/memory-leak-smoke/README.md). It contains only local Prometheus observations from the bounded memory-leak scenario; public benchmark rows are kept separate. Re-run experiments with `python -m selfheal.experiment --fault memory-leak ...`; each run receives a unique ID and ground truth is timestamped by the injector.

## Measured local result

The local kind smoke trial used a five-second collection interval. It recorded 22 samples: 4 normal and 18 labeled `memory-leak` (4 during injection, 14 afterwards while memory stayed high). The observed median sampling interval was 5.039 seconds. The injector had a planned duration of 45 seconds but stopped after 16.18 seconds when its configured memory cap returned HTTP 429. Working-set memory ranged from 38,883,328 to 240,947,200 bytes.

The monitor detected a later sustained high-memory state and proposed a `demo-app` restart with confidence 0.82. Deterministic policy allowed that action. The live rollout replaced the pod, and working-set memory subsequently measured 39,387,136 bytes. A correlated verification retry recorded `healthy`, with 0.509 successful requests/second and zero 5xx. The initial verifier treated an absent 5xx series as missing evidence; the verifier was corrected to interpret that absent series as zero and the retry succeeded.

This is one operational smoke trial. It does not support reliable model training, statistical significance, a production prediction claim, MTTD/MTTR, or a comparison against a reactive baseline. The public benchmark workflows are documented separately in [experiments.md](experiments.md); their measured thresholds also have high false-alarm rates.

## New release-rollback demo and recorded smoke checks

The current branch adds a release manager that builds an uploaded demo-app version, records the previous image only when it is healthy, and offers rollback through the same policy and audit path. The console can inject memory leak, gradual leak, connection-pool exhaustion, traffic spike, and all-pods-down scenarios. A reactive alert-only mode and `selfheal.trial_report` were added for a paired comparison. The gradual memory forecast is a linear fit over recent memory samples; it is not a trained prediction model.

The teammate handoff records one smoke run per scenario: gradual leak (warning at 68 s, healthy at 161 s), bad release (detected at 12 s, healthy at 86 s), memory leak (25 s, 43 s), stuck connections (2 s, 162 s), traffic spike (57 s, 98 s), and all pods down (2 s, 43 s). These are single-run demonstration timings from the handoff, not repeatable benchmark results; their per-trial telemetry/audit bundle is not committed. The handoff also records an approval-gated restart rehearsal. The browser-based upload flow, policy save flow, startup-after-reboot path, and a complete reactive baseline remain to be rehearsed.

No matched reactive-vs-self-healing study has been completed. Do not present these six one-off timings as statistically meaningful recovery rates or as evidence that ML predicts failures.

## Safety and model governance

- The LLM receives only a bounded packet of metrics, anomaly reasons, and at most 20 log lines.
- The response must match a strict schema; evidence strings must exactly match supplied facts.
- Invalid, unavailable, or unsupported model responses fall back to deterministic rules; one initial live response exercised this fallback before a valid retry.
- The LLM cannot call tools or access the cluster. A deterministic policy validates its proposal.
- Autonomous recovery is restricted to the allowlisted demo Deployment, with a 120-second minimum cooldown; scale-up is capped at four replicas, scale-down is disabled, and rollback is allowed only to a recorded known-good image for a recent release.
- `DRY_RUN=true` is the default. A Kubernetes API success alone is not considered recovery.
- Keep API keys in the ignored `.env`; never commit them or place them in `.env.example`.

## Remaining research work

1. Rehearse the full bad-release upload, incident analysis, policy decision, rollback, and independent health verification flow; save a screen recording.
2. Exercise the console upload, policy-save, reset, and startup script after reboot. The handoff currently marks these paths untried.
3. Run matched reactive and self-healing trials with the same faults/workloads. Store raw telemetry, ground truth, and audit logs for every run, then use `selfheal.trial_report`.
4. Collect enough independent local trials to train and group-split models using the same features as the live Prometheus collector. Do not connect the AIOpsArena model to live metrics until schemas match and evaluation supports it.
5. Correct and re-run the public benchmark future-label target: `label_future_failures` currently includes samples already inside a fault window, which can inflate prediction metrics.
6. Add Loki/OpenTelemetry, a multi-service app, or node failures only after the demo and report are reproducible; these are outside the five-hour closeout.

## Selected references

- Liu, F. T., Ting, K. M., and Zhou, Z.-H. “Isolation Forest.” IEEE ICDM, 2008.
- Chen et al. “AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds.” arXiv:2501.06706, 2025.
- Ahmed et al. “Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models.” arXiv:2301.03797, 2023.
- Wang et al. “RCAgent: Cloud Root Cause Analysis by Autonomous Agents with Tool-Augmented Large Language Models.” arXiv:2310.16340, 2023.
- Shetty et al. “Building AI Agents for Autonomous Clouds: Challenges and Design Principles.” arXiv:2407.12165, 2024.
