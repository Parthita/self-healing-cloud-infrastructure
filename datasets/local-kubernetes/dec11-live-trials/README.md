# Local kind fault-injection trials (2026-12-10)

This is a small, measured dataset collected from the project's local `kind`
cluster through Prometheus. It is not generated or augmented synthetic data.

## Contents

- `telemetry.csv`: 58 rows, collected at approximately five-second intervals,
  with 6 Prometheus signals and ground-truth labels.
- `ground_truth.jsonl`: the start/end timestamps for each included fault run.
- `manifest.json`: run IDs, counts, label balance, and collection caveats.
- `model-evaluation.json`: grouped holdout scores for the two project ML
  baselines.
- `pipeline-evidence.json`: a sanitized audit excerpt from the completed
  memory-leak self-healing cycle.

| Fault | Samples | Labeled fault samples |
|---|---:|---:|
| Memory leak | 17 | 10 |
| HTTP 5xx | 17 | 13 |
| Memory pressure | 13 | 5 |
| Pod crash | 11 | 3 |
| **Total** | **58** | **31** |

The remaining 27 samples are labeled normal by the documented windowing rule.
These are four single trials, one per fault type. They demonstrate collection,
labeling, feature engineering, and a small grouped experiment; they are far too
small to support a claim of production accuracy or industry-standard coverage.
The labels cover observed impact until the collector's recovery rule identifies
a healthy streak, so fault-labeled samples can extend beyond the injector's
start/end interval.

The grouped model experiment trains on three trial IDs and tests on the fourth
(13 samples). At its selected threshold, Isolation Forest had zero precision
and recall. The three-sample Random Forest predictor had 0.54 precision, 1.00
recall, and a 1.00 false-positive rate (about 715 false alarms/hour at the
observed sampling interval). That is weak and unstable performance; it is
reported as a measured negative result, not a model success claim. The model
files were fitted into `/tmp` and are not committed or loaded by the live
controller.

## Reproduce

With the local cluster, Prometheus, app port-forward, and dependencies running:

```bash
python -m selfheal.experiment --fault memory-leak --baseline-seconds 20 --duration 25 --recovery-seconds 40 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault http-5xx --baseline-seconds 20 --duration 25 --recovery-seconds 40 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault memory-pressure --baseline-seconds 15 --duration 20 --recovery-seconds 30 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.experiment --fault pod-crash --baseline-seconds 15 --duration 10 --recovery-seconds 30 --interval-seconds 5 --output data/telemetry-local.csv
python -m selfheal.train --input datasets/local-kubernetes/dec11-live-trials/telemetry.csv --report reports/local-kind-evaluation.json --model-dir /tmp/local-kind-models --horizon-samples 3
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
