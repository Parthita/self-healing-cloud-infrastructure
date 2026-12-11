# Synthetic demo telemetry (`demodata`)

This package is **simulated data**, not telemetry collected from Kubernetes or
Chaos Mesh. The seven-day timestamp range is a generated replay timeline. Use it
only to demonstrate charts, fault labels, and data-processing code; do not mix it
with measured trials or report its model scores as real-cluster validation.

## Files

- `demodata.csv`: 9,418 generated rows for six demo metrics. Every row includes
  `data_origin=synthetic_simulation` and `is_synthetic=true`.
- `demodata-ground-truth.jsonl`: generated fault-event times and labels.
- `demodata-manifest.json`: simulated time range, sampling interval, seed,
  label counts, and provenance warning.

The script generates normal-looking baseline periods and six simulated runs of
each fault type: memory leak, HTTP 5xx, memory pressure, pod crash, and traffic
spike. The nominal spacing is about 64 seconds so 9,418 rows cover seven days.
These are generated patterns, not observations or independent experimental
trials.

## Recreate

```bash
python scripts/generate_synthetic_demo.py \
  --output datasets/synthetic-demo/demodata.csv \
  --rows 9418 --days 7 --seed 42
```

The measured project dataset remains separate at
`datasets/local-kubernetes/dec11-live-trials/`.
