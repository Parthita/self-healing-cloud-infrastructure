# Local kind fault-injection trials (2026-12-11)

This dataset contains measured Prometheus rows from the project's local `kind`
cluster. Faults were deliberately injected; telemetry values are not fabricated
or augmented.

## Contents

- `telemetry.csv`: 317 rows at approximately five-second intervals, with six
  Prometheus signals and ground-truth labels.
- `ground_truth.jsonl`: start/end timestamps for included fault runs.
- `manifest.json`: per-run counts, reset metadata, and collection caveats.
- `model-evaluation.json`: grouped holdout scores for the local ML baselines.
- `pipeline-evidence.json`: sanitized audit evidence for one completed
  memory-leak recovery cycle.

| Scenario | Runs | Rows | Scenario-labeled rows |
|---|---:|---:|---:|
| No-injection control | 4 | 105 | 105 normal |
| Memory leak | 4 | 46 | 19 fault |
| HTTP 5xx | 4 | 46 | 32 fault |
| Memory pressure | 4 | 42 | 14 fault |
| Pod crash | 4 | 40 | 15 fault |
| Traffic spike | 4 | 38 | 12 fault |
| **Total** | **24** | **317** | **225 normal, 92 fault** |

Five trials were collected with an explicit Kubernetes reset, an 80-second
settle, and measured healthy pretrial metrics: one control and one each for
HTTP 5xx, memory pressure, pod crash, and traffic spike. The other twenty runs
were not all reset between trials, so residual state may carry over. Grouped
holdout keeps samples from one run together but cannot remove cross-run
carryover. This is a small exploratory dataset, not industry-scale coverage or
evidence of production accuracy. Labels can extend past injection end until
telemetry returns to a healthy streak.

## Model evaluation

The fixed experiment-group holdout trains on 18 runs (255 rows) and tests on
six runs (62 rows). Logistic anomaly detection measured 0.571 precision,
0.267 recall, and 0.188 false-positive rate. Isolation Forest measured 0.200
precision, 0.033 recall, and 0.125 false-positive rate. The Random Forest
three-sample (about 15-second) failure predictor measured 0.857 precision,
0.462 recall, and 0.053 false-positive rate on the 32 test rows taken outside a fault. Those scores come from one small,
fixed split and should not be treated as stable performance estimates. The
offline models are not connected to live recovery; the live controller uses
thresholds and a short-range memory trend before LLM diagnosis and policy.

## Reproduce

With the local cluster, Prometheus, and dependencies running, use the reset
helper for isolated trials. It waits for deployment rollouts, settles for 80
seconds, checks baseline health, records pretrial signals, and labels samples:

```bash
python scripts/run_reset_trial.py --fault memory-leak
python scripts/run_reset_trial.py --fault http-5xx
python scripts/run_reset_trial.py --fault memory-pressure
python scripts/run_reset_trial.py --fault pod-crash
python scripts/run_reset_trial.py --fault traffic-spike
python scripts/run_reset_trial.py --fault normal
python scripts/package_local_trials.py \
  --input data/telemetry-fast.csv data/telemetry-repeats.csv \
    data/telemetry-clean-control.csv data/telemetry-clean-trials.csv \
    data/telemetry-reset-trials.csv \
  --ground-truth data/ground_truth.jsonl \
  --output datasets/local-kubernetes/dec11-live-trials
python -m selfheal.evaluation \
  --input datasets/local-kubernetes/dec11-live-trials/telemetry.csv \
  --output datasets/local-kubernetes/dec11-live-trials/model-evaluation.json \
  --horizon-samples 3
```

The predictor horizon is three observed samples, about 15 seconds at the
measured cadence. Keep these results separate from public benchmark
results, which use different features and labels.

## Live pipeline evidence

One completed memory-leak run reached 252,383,232 bytes of working-set memory.
The audit records the LLM proposing `restart`, an independent review agreeing,
policy allowing the action, Kubernetes execution, and healthy verification.
This demonstrates one end-to-end path; it is not a repeated recovery-rate
estimate.
