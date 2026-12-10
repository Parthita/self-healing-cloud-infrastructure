# Local kind fault-injection trials (2026-12-10)

This dataset contains measured Prometheus rows from the project's local `kind`
cluster. The faults are deliberate controlled injections; no telemetry values
are fabricated or augmented.

## Contents

- `telemetry.csv`: 262 rows, collected at approximately five-second intervals,
  with 6 Prometheus signals and ground-truth labels.
- `ground_truth.jsonl`: the start/end timestamps for each included fault run.
- `manifest.json`: run IDs, counts, label balance, and collection caveats.
- `model-evaluation.json`: grouped holdout scores for the three project ML
  baselines.
- `pipeline-evidence.json`: a sanitized audit excerpt from the completed
  memory-leak self-healing cycle.

| Scenario | Runs | Rows | Scenario-labeled rows |
|---|---:|---:|---:|
| No-injection control | 4 | 105 | 105 normal |
| Memory leak | 3 | 35 | 16 fault |
| HTTP 5xx | 3 | 35 | 23 fault |
| Memory pressure | 3 | 31 | 11 fault |
| Pod crash | 3 | 29 | 11 fault |
| Traffic spike | 3 | 27 | 9 fault |
| **Total** | **19** | **262** | **192 normal, 70 fault** |

There are three runs for each of five injected fault types, plus four
no-injection controls. One control was captured after a Kubernetes reset and
75-second settling period; its ground-truth start record includes the measured
pretrial signals. The other trials were sequential without a mandatory reset
between every run, so residual state may carry over. This supports exploratory
grouped analysis, but not a claim of production accuracy or industry-standard
coverage. The group split prevents samples from the same run appearing in both
sets; it does not remove cross-run carryover.
The labels cover observed impact until the collector's recovery rule identifies
a healthy streak, so fault-labeled samples can extend beyond the injector's
start/end interval.

The grouped model experiment trains on 14 trial IDs and tests on five
(87 samples). On this holdout, logistic anomaly detection measured 0.545
precision, 0.462 recall, and 0.068 false-positive rate. Isolation Forest
measured zero precision and recall, with a 0.162 false-positive rate. The
three-sample Random Forest predictor measured 0.273 precision, 0.188 recall,
and a 0.113 false-positive rate (about 81 false alarms/hour). These are weak,
unstable results from one fixed split with possible state carryover; they are
not a production accuracy claim. The model files were fit into `/tmp` and are
not committed or loaded by the live controller.

## Reproduce

With the local cluster, Prometheus, app port-forward, and dependencies running,
reset the demo workload before each trial and wait at least 75 seconds for
previous Prometheus windows to clear. Reopen the app port-forward after the
reset. This avoids the cross-run carryover present in part of the committed
exploratory set:

```bash
python -m selfheal.release --reset
sleep 90
python -m selfheal.experiment --fault memory-leak --baseline-seconds 10 --duration 12 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault http-5xx --baseline-seconds 10 --duration 12 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault memory-pressure --baseline-seconds 10 --duration 12 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault pod-crash --baseline-seconds 10 --duration 12 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault traffic-spike --baseline-seconds 10 --duration 12 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault normal --baseline-seconds 10 --duration 120 --recovery-seconds 20 --interval-seconds 5 --output data/telemetry-local.csv
python scripts/package_local_trials.py --input data/telemetry-local.csv --ground-truth data/ground_truth.jsonl --output datasets/local-kubernetes/dec11-live-trials
python -m selfheal.train --input datasets/local-kubernetes/dec11-live-trials/telemetry.csv --report datasets/local-kubernetes/dec11-live-trials/model-evaluation.json --model-dir /tmp/local-kind-models --horizon-samples 3
```

The training command fits Isolation Forest on normal training rows and a
Random Forest for a three-sample (about 15-second) failure horizon. Keep the
local model artifacts separate from the public benchmark artifacts: their
feature schema and evidence are different. The live controller currently uses
threshold-based incident triggers plus a short-range linear memory trend; its
LLM proposes a recovery action, while policy and the Kubernetes executor
control execution.

## Live pipeline evidence

The completed memory-leak run reached 252,383,232 bytes of working-set memory.
The audit trail records the LLM diagnosis proposing `restart`, the independent
review agreeing, policy allowing the action, Kubernetes execution, and
verification returning `healthy`. Exact timestamps and sanitized values are in
`pipeline-evidence.json`. This one successful run is a demonstration, not a
repeatable success-rate estimate.

Raw collection output and full audit logs remain in ignored local `data/` files;
the committed files here are the minimal measured rows and ground truth needed
to inspect and reproduce the research exercise.
