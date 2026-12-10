# Presentation brief

## Project

**AI-Powered Self-Healing Cloud Infrastructure using Predictive Failure Detection and Policy-Governed Autonomous Recovery**

### Problem and research question

Kubernetes can restart an exited container, but it does not diagnose every service failure or decide whether a wider recovery action is safe. This prototype asks whether live service telemetry, ML risk signals, an evidence-bounded LLM proposal, and a deterministic policy gate can be combined into a recover-and-verify loop on one laptop.

### System design

`Prometheus metrics + pod logs → anomaly/risk signals → LLM diagnosis and action proposal → policy gate → Kubernetes executor → independent verification → JSONL audit`

The LLM has no Kubernetes credentials. It returns a typed proposal; policy checks the action, target, confidence, cooldown, replica bounds, and approval rules before the executor can act. Verification checks new telemetry after execution.

### Dataset and method

Show `datasets/local-kubernetes/dec11-live-trials/manifest.json`, then `telemetry.csv` and `ground_truth.jsonl`. The bundle is made from live Prometheus samples and fault-injector start/end events on the local kind cluster. Failed trials are excluded. The manifest contains the exact current run count, per-scenario sample count, and label count. The separate `memory-leak-smoke/` bundle adds an earlier live run. Neither local set is mixed with public benchmark rows.

The current bundle contains 262 samples from 19 completed runs: three each for five injected fault types and four no-injection controls. One control followed a Kubernetes reset and 75-second settle with 39.4 MB measured starting memory. The exact per-run and label counts are in the manifest. A separate 22-row memory-leak smoke set is also committed. Other runs were sequential without a mandatory reset between each; residual state may carry over, so present the model scores as exploratory. Public-data work is separate: AIOpsArena `single/case1` was processed into 2,241 rows, and GAIA Companion `metric_detection` into 2,833,638 labeled points. The raw archives are not committed because of size and source-license uncertainty. `docs/datasets.md` gives official source links and reproduction commands.

Features are rolling-window summaries of CPU, memory, restarts, request rate, 5xx rate, and p95 latency. Evaluation holds out complete experiment IDs. Isolation Forest is fit to normal training rows; a Random Forest predicts faults in the next three samples (about 15 seconds). Public data is evaluated separately because its schemas and labels differ.

### Results to report

Use the exact `model-evaluation.json` in the local dataset bundle. The group holdout uses 14 experiment IDs for training and five for test. Current scores: logistic anomaly baseline 0.545 precision / 0.462 recall; Isolation Forest 0 / 0; Random Forest 15-second failure predictor 0.273 / 0.188 with 0.113 false-positive rate. These are weak, uncertain results from 19 sequential runs, possible cross-run carryover, and one fixed split; state that clearly. Public-data evaluations are also weak: AIOpsArena Isolation Forest recall is 1.0 but its false-positive rate is 1.0; GAIA Isolation Forest recall is below 0.01. Reports are in `reports/aiopsarena-case1.json` and `reports/gaia-metric-detection.json`.

More detail for questions: on AIOpsArena, Isolation Forest measured 0.045 precision / 1.0 recall / 1.0 false-positive rate, and Random Forest prediction measured 0.057 / 1.0 / 1.0. On GAIA point anomalies, Isolation Forest measured 0.00079 precision / 0.00885 recall / 0.091 false-positive rate. These source-specific evaluations do not measure transfer to the local Kubernetes workload.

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

- The live controller currently triggers on deterministic telemetry thresholds and a straight-line memory trend. The trained offline ML artifacts are evaluated but do not drive live recovery.
- The 262-row local set is a controlled prototype dataset, not industry-scale data. Report its exact counts from the manifest and do not call it statistically representative.
- The LLM suggests an action; deterministic policy is the authority that permits or blocks execution.
- The prototype uses one demo application and Prometheus. It does not yet include Loki, OpenTelemetry traces, a multi-service workload, or node-failure experiments.
- Do not claim production-grade accuracy, an industry-standard dataset size, or a measured MTTD/MTTR comparison without repeated matched trials.

For source-by-source licensing, commands, and the complete project status, see [datasets.md](datasets.md), [project research handoff](project-research-handoff.md), and [handover.md](../handover.md).
