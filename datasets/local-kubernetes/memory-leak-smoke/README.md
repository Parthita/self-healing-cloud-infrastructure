# Local memory-leak smoke dataset

This small dataset contains real Prometheus observations from one run of the project's bounded `memory-leak` fault on a local kind cluster. It is project-generated data; no public benchmark rows or synthetic metric values are mixed in.

## Files

- `telemetry.csv`: 22 samples at a median cadence of 5.039 seconds.
- `ground_truth.jsonl`: the injector's UTC start/end records for this run. Labels in the CSV are assigned from those timestamps, not from model output.
- `metadata.json`: trial ID, scenario, sample counts, cadence, memory range, and caveats.

## Schema

| Column | Meaning |
|---|---|
| `timestamp` | UTC sample time |
| `fault_label` | `normal` or `memory-leak`, assigned from the ground-truth interval |
| `experiment_id` | Unique trial identifier; use this to group samples during evaluation |
| `cpu_cores` | Demo pod CPU usage in cores |
| `memory_bytes` | Demo pod working-set memory |
| `pod_restarts` | Container restart increase over the collection window |
| `http_requests_per_second` | Observed request rate |
| `http_5xx_per_second` | 5xx request rate; blank means Prometheus had no matching series |
| `request_latency_p95_seconds` | p95 latency from the demo histogram |

## Observed outcome

The run produced 18 normal and 4 fault-labeled samples. The planned injection duration was 45 seconds, but the bounded fault endpoint stopped after 16.18 seconds when it reached its configured safety cap and returned HTTP 429. Working-set memory ranged from 38,883,328 to 240,947,200 bytes. The separate recovery run restarted the demo Deployment and independent Prometheus verification recorded healthy traffic.

This is a smoke artifact, not enough data to train or evaluate a reliable model. Do not use it for statistical claims or row-random train/test splitting. Collect multiple distinct experiment IDs before fitting a local predictor.

## Reproduce

With the cluster, Prometheus port-forward, and demo service running:

```bash
python -m selfheal.experiment \
  --fault memory-leak \
  --baseline-seconds 20 \
  --duration 45 \
  --recovery-seconds 45 \
  --interval-seconds 5 \
  --output data/telemetry-local.csv
```

The command prints a new trial ID. Keep telemetry grouped by `experiment_id`; each run has its own ground-truth interval.
