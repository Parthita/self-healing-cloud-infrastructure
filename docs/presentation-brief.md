# Presentation brief

## Project

**AI-Powered Self-Healing Cloud Infrastructure using Predictive Failure Detection and Policy-Governed Autonomous Recovery**

### Problem and research question

Kubernetes can restart an exited container, but it does not diagnose every service failure or decide whether a wider recovery action is safe. This prototype asks whether live service telemetry, a memory trend forecast, an evidence-bounded LLM proposal, and a deterministic policy gate can be combined into a recover-and-verify loop on one laptop.

### System design

`Prometheus metrics + pod logs → threshold, log and trend signals → LLM diagnosis and action proposal → policy gate → Kubernetes executor → independent verification → JSONL audit`

The LLM has no Kubernetes credentials. It returns a typed proposal; policy checks the action, target, confidence, cooldown, replica bounds, and approval rules before the executor can act. Verification checks new telemetry after execution.

### Dataset and method

Show `datasets/local-kubernetes/dec11-live-trials/manifest.json`, then `telemetry.csv` and `ground_truth.jsonl`. The bundle is made from live Prometheus samples and fault-injector start/end events on the local kind cluster. Failed trials are excluded. The manifest contains the exact current run count, per-scenario sample count, and label count. The separate `memory-leak-smoke/` bundle adds an earlier live run. Neither local set is mixed with public benchmark rows.

The current bundle contains 317 samples from 24 completed runs: four each for five injected fault types and four no-injection controls. Five runs (one control and four faults) followed a Kubernetes reset and 80-second settle with healthy measured starting signals. Nineteen earlier runs may have residual state; see the manifest. A separate 22-row memory-leak smoke set is also committed. Public-data work is separate: AIOpsArena `single/case1` was processed into 2,241 rows, and GAIA Companion `metric_detection` into 2,833,638 labeled points. The raw archives are not committed because of size and source-license uncertainty. `docs/datasets.md` gives official source links and reproduction commands.

Features are rolling-window summaries of CPU, memory, restarts, request rate, 5xx rate, and p95 latency. Evaluation holds out complete experiment IDs. Isolation Forest is fit to normal training rows; a Random Forest predicts faults in the next three samples (about 15 seconds). Public data is evaluated separately because its schemas and labels differ.

### Results to report

Use the exact `model-evaluation.json` in the local dataset bundle. The group holdout uses 18 experiment IDs for training and six for test (62 samples). Current scores: logistic anomaly baseline 0.571 precision / 0.267 recall; Isolation Forest 0.200 / 0.033 with 0.125 false-positive rate; Random Forest 15-second failure predictor 0.857 / 0.462 with 0.053 false-positive rate, scored on the 32 test rows taken outside a fault (13 followed by one). These come from one small fixed split; possible state carryover affects earlier runs. Present them as exploratory, not evidence of dependable prediction. Public-data evaluations are also weak: AIOpsArena Isolation Forest recall is 1.0 but its false-positive rate is 1.0; GAIA Isolation Forest recall is below 0.01. Reports are in `reports/aiopsarena-case1.json` and `reports/gaia-metric-detection.json`.

More detail for questions: on AIOpsArena, Isolation Forest measured 0.045 precision / 1.0 recall / 1.0 false-positive rate, and Random Forest prediction measured 0.057 / 1.0 / 1.0 (computed before the prediction-label fix of 11 December 2026 and not re-run since). On GAIA point anomalies, Isolation Forest measured 0.00079 precision / 0.00885 recall / 0.091 false-positive rate. These source-specific evaluations do not measure transfer to the local Kubernetes workload.

The live memory-leak audit excerpt is `pipeline-evidence.json`. It records the observed memory, LLM restart proposal, independent review, policy decision, real Kubernetes restart, and healthy verification. This demonstrates the architecture. It does not establish repeated recovery accuracy.

### Three-minute demo

1. Open the local console and show healthy traffic plus the audit view.
2. Trigger one bounded memory-leak scenario (or use the recorded evidence if the model API is rate-limited).
3. Show the incident packet: Prometheus memory, relevant logs, and the LLM's structured diagnosis.
4. Show the independent review and deterministic policy decision.
5. Show the restart event and post-action healthy verification.
6. Open `telemetry.csv` and point to the matching experiment ID and label in `ground_truth.jsonl`.

Keep `DRY_RUN=false` only for the already configured local demo cluster. Use the runbook to reset it after rehearsal. Do not repeatedly trigger the LLM immediately before presenting; free-model rate limits can delay the response.

### Claims and limitations

- The live controller triggers on deterministic telemetry thresholds and a straight-line memory trend. A model trained on public RCAEval data shows an advisory warning when metrics look abnormal; it never drives recovery. It detects, it does not predict, and it misses error-only faults. A separate decision-model estimate of failure within two minutes is advisory; in a small replay it rose during a gradual leak and missed a fast one, so quote no accuracy for it.
- The 317-row local set is a controlled prototype dataset, not industry-scale data. Report its exact counts from the manifest and do not call it statistically representative.
- The LLM suggests an action; deterministic policy is the authority that permits or blocks execution.
- The prototype uses one demo application and Prometheus. It does not yet include Loki, OpenTelemetry traces, a multi-service workload, or node-failure experiments.
- Do not claim production-grade accuracy, an industry-standard dataset size, or a measured MTTD/MTTR comparison without repeated matched trials.

For source-by-source licensing, commands, and the complete project status, see [datasets.md](datasets.md), [project research handoff](project-research-handoff.md), and [handover.md](../handover.md).
