# Contracts and invariants

## Incident packet

```json
{
  "incident_id": "uuid",
  "observed_at": "RFC3339 timestamp",
  "signals": {
    "anomaly_score": 0.42,
    "failure_probability": 0.81,
    "metrics": {"cpu_cores": 0.4, "memory_bytes": 123456},
    "log_lines": ["bounded recent log evidence"]
  }
}
```

## RCA proposal

```json
{
  "cause": "short root-cause hypothesis",
  "evidence": ["metric or log evidence with timestamps"],
  "confidence": 0.0,
  "action": "restart | scale | rollback | none",
  "target": "demo-app",
  "rationale": "why the action could address the incident"
}
```

## Invariants

- LLM output is untrusted input and must pass Pydantic validation.
- LLM has no Kubernetes credentials and no tool access.
- Policy engine validates action, target, confidence, cooldown, and resource ceilings.
- Executor defaults to dry-run and has a second target allowlist.
- Rollback is permitted only for a recent release when a known-good demo image is explicitly recorded; the organisation policy can require approval or block it.
- Verification is independent of the executor's API response.
- Every stage writes an audit event with a timestamp and correlation/experiment ID.
