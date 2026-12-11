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
| Execute | Kubernetes Python client acts only on the `demo-app` Deployment. Recovery actions include restart, bounded scale-up, scale-down to one pod after sustained low load, and conditional rollback to a recorded known-good image; dry-run remains the default. |
| Verify | Post-action Prometheus checks for successful traffic, 5xx rate, and memory recovery; every decision is audit logged |

## Implementation and reproducibility

The API, monitor, browser-based operations console, local demo service, Prometheus stack, fault injector, experiment collector, dataset adapters, evaluation code, policy engine, executor, and audit log run on one laptop. No separate application server is required. For a fast backend walkthrough, start the local cluster as described in the main [README](../README.md), then open `http://127.0.0.1:8080`. The console includes release upload, incident view, audit history, scenarios, and organisation policy. A live OpenRouter `openrouter/free` request returned a schema-valid proposal citing exact supplied evidence (`action=none`, confidence 0.90); policy did not execute anything. One initial response failed validation and triggered the deterministic fallback, while a retry succeeded. Treat this as integration verification, not measured RCA accuracy.

The project-owned observations are published separately from public data: the original [memory-leak smoke set](../datasets/local-kubernetes/memory-leak-smoke/README.md) and a newer [multi-scenario local set](../datasets/local-kubernetes/dec11-live-trials/README.md). Both contain real Prometheus observations from the local kind cluster and timestamped injector ground truth. Public benchmark rows are kept separate. Re-run a scenario with `python -m selfheal.experiment --fault memory-leak ...`; each run receives a unique ID.

## Measured local result

The local kind smoke trial used a five-second collection interval. It recorded 22 samples: 4 normal and 18 labeled `memory-leak` (4 during injection, 14 afterwards while memory stayed high). The observed median sampling interval was 5.039 seconds. The injector had a planned duration of 45 seconds but stopped after 16.18 seconds when its configured memory cap returned HTTP 429. Working-set memory ranged from 38,883,328 to 240,947,200 bytes.

The monitor detected a later sustained high-memory state and proposed a `demo-app` restart with confidence 0.82. Deterministic policy allowed that action. The live rollout replaced the pod, and working-set memory subsequently measured 39,387,136 bytes. A correlated verification retry recorded `healthy`, with 0.509 successful requests/second and zero 5xx. The initial verifier treated an absent 5xx series as missing evidence; the verifier was corrected to interpret that absent series as zero and the retry succeeded.

This is one operational smoke trial. It does not support reliable model training, statistical significance, a production prediction claim, MTTD/MTTR, or a comparison against a reactive baseline. The public benchmark workflows are documented separately in [experiments.md](experiments.md); their measured thresholds also have high false-alarm rates.

## Local dataset and ML results

Twenty-four completed runs were collected from kind and Prometheus at a median 5.035-second interval. The committed set has 317 rows: 225 normal and 92 fault-labeled. It contains four no-injection controls (105 rows total) and four runs each of memory leak (46 rows, 19 fault-labeled), HTTP 5xx injection (46, 32), memory pressure (42, 14), pod crash (40, 15), and traffic spike (38, 12). Five trials (one control and four fault runs) followed a Kubernetes reset and 80-second settle; ground truth records their measured pretrial metrics. Nineteen earlier trials may contain residual state because resets were not enforced between every run. Fault labels follow observed impact until the collector sees a healthy streak, so they can continue after injection ends.

The project trained three local-feature baselines with rolling-window statistics and a run-group holdout: 18 experiment IDs for training and six for test (62 samples). Logistic anomaly detection measured 0.571 precision, 0.267 recall, 0.364 F1, and 0.188 false-positive rate. Isolation Forest measured 0.200 precision, 0.033 recall, 0.057 F1, and 0.125 false-positive rate. The Random Forest three-sample (about 15-second) future-failure predictor measured 0.857 precision, 0.462 recall, 0.600 F1, and 0.053 false-positive rate (about 38 false alarms per hour) on the 32 test rows taken outside a fault. These are one small fixed split with possible carryover in earlier trials, not a stable performance estimate. No model is saved or wired into the running controller.

Public data training is separate: the AIOpsArena `single/case1` source contains 2,241 processed rows and was used to fit the benchmark Isolation Forest and Random Forest. GAIA `metric_detection` contains 2,833,638 processed labeled points and is evaluated separately for point anomaly detection. The raw public files are not committed due to size and source-license uncertainty. Neither public model uses local feature names, and neither is used by live recovery. Exact sources, commands, caveats, and reports are in [datasets.md](datasets.md).

The memory-leak run from the new set provides a completed live-loop record: the LLM proposed a restart at 252,383,232 working-set bytes, the independent model agreed, deterministic policy allowed the action, Kubernetes executed it with `DRY_RUN=false`, and independent verification returned `healthy`. The sanitized event sequence is committed as `pipeline-evidence.json` beside the telemetry and ground truth.

Do not present the 24 runs or the model scores as production performance, industry-standard data volume, repeated-run success rates, or proof that ML drives live recovery. The live controller currently uses thresholds and a linear memory trend, then LLM diagnosis and deterministic policy.

## New release-rollback demo and recorded smoke checks

The current branch adds a release manager that builds an uploaded demo-app version, records the previous image only when it is healthy, and offers rollback through the same policy and audit path. The console can inject memory leak, gradual leak, connection-pool exhaustion, traffic spike, and all-pods-down scenarios. A reactive alert-only mode and `selfheal.trial_report` were added for a paired comparison. The gradual memory forecast is a linear fit over recent memory samples; it is not a trained prediction model.

The teammate handoff records one smoke run per scenario: gradual leak (warning at 68 s, healthy at 161 s), bad release (detected at 12 s, healthy at 86 s), memory leak (25 s, 43 s), stuck connections (2 s, 162 s), traffic spike (57 s, 98 s), and all pods down (2 s, 43 s). These are single-run demonstration timings from the handoff, not repeatable benchmark results; their per-trial telemetry/audit bundle is not committed. The handoff also records an approval-gated restart rehearsal. The browser-based upload flow, policy save flow, startup-after-reboot path, and a complete reactive baseline remain to be rehearsed.

No matched reactive-vs-self-healing study has been completed. Do not present these six one-off timings as statistically meaningful recovery rates or as evidence that ML predicts failures.

## Safety and model governance

- The LLM receives only a bounded packet of metrics, anomaly reasons, and at most 20 log lines.
- The response must match a strict schema; evidence strings must exactly match supplied facts.
- Invalid, unavailable, or unsupported model responses fall back to deterministic rules; one initial live response exercised this fallback before a valid retry.
- The LLM cannot call tools or access the cluster. A deterministic policy validates its proposal.
- Autonomous recovery is restricted to the allowlisted demo Deployment, with a 120-second minimum cooldown; scale-up is capped at four replicas, scale-down goes only to one pod after sustained low load, and rollback is allowed only to a recorded known-good image for a recent release.
- `DRY_RUN=true` is the default. A Kubernetes API success alone is not considered recovery.
- Keep API keys in the ignored `.env`; never commit them or place them in `.env.example`.

## Remaining research work

1. Rehearse the full bad-release upload, incident analysis, policy decision, rollback, and independent health verification flow; save a screen recording.
2. Exercise the console upload, policy-save, reset, and startup script after reboot. The handoff currently marks these paths untried.
3. Run matched reactive and self-healing trials with the same faults/workloads. Store raw telemetry, ground truth, and audit logs for every run, then use `selfheal.trial_report`.
4. Collect repeated, matched reactive/self-healing trials and expand the local set before treating its model scores as reliable. Keep the current fitted local files out of live recovery until repeated grouped evaluation supports it.
5. Add Loki/OpenTelemetry, a multi-service app, or node failures only after the demo and report are reproducible; these are outside the five-hour closeout.

## Selected references

- Liu, F. T., Ting, K. M., and Zhou, Z.-H. “Isolation Forest.” IEEE ICDM, 2008.
- Chen et al. “AIOpsLab: A Holistic Framework to Evaluate AI Agents for Enabling Autonomous Clouds.” arXiv:2501.06706, 2025.
- Ahmed et al. “Recommending Root-Cause and Mitigation Steps for Cloud Incidents using Large Language Models.” arXiv:2301.03797, 2023.
- Wang et al. “RCAgent: Cloud Root Cause Analysis by Autonomous Agents with Tool-Augmented Large Language Models.” arXiv:2310.16340, 2023.
- Shetty et al. “Building AI Agents for Autonomous Clouds: Challenges and Design Principles.” arXiv:2407.12165, 2024.
