# Architecture and safety

## Components

| Stage | Component | Contract |
|---|---|---|
| Observe | selfheal.collector queries local Prometheus | Typed numeric metric values plus scrape errors |
| Detect | selfheal.loop uses CPU, memory, restart, HTTP 5xx and latency guardrails plus a log-pattern filter | A signal is an alert, never proof of cause |
| Predict | selfheal.forecast fits a straight line to recent memory use | Estimated seconds to the alert threshold; not a trained model |
| Diagnose / Plan | Optional OpenAI-compatible LLM analyzes a bounded packet of metrics, anomaly reasons and up to 20 pod log lines, returning a schema-validated RecoveryProposal; deterministic rules are the no-key/offline fallback | The LLM receives no shell, tools or Kubernetes client; it proposes only |
| Govern | PolicyEngine checks action/target allowlist, confidence, cooldown, replica ceiling, organisation modes and release availability for rollback | Low confidence requests enter pending approvals |
| Execute | Kubernetes Python API acts only on the demo-app Deployment: restart, bounded scale-up, scale-down to one idle pod, or rollback to a recorded known-good release | Rechecks target/action/replica bounds; DRY_RUN defaults true |
| Verify | Independent Prometheus window after the action | Requires evidence of service traffic and symptom improvement; timeout is unresolved |
| Record | JSON Lines audit + pending approval/policy state | Incident IDs connect observation, diagnosis, decision, action and verification |

The web console is served by a host-local FastAPI control API. Bind that API to 127.0.0.1 as documented; do not publish it outside the local machine. The demo fault endpoints are intended for the local kind cluster only.

## Control flow

```mermaid
sequenceDiagram
  participant P as Prometheus
  participant M as Monitor/API
  participant D as Diagnosis
  participant G as Policy
  participant K as Kubernetes executor
  participant V as Verifier
  participant A as Audit/dashboard
  P->>M: time series snapshot
  M->>A: observation and detection event
  M->>D: metrics + anomaly reasons + bounded pod log tail
  D->>G: LLM/rule proposal validated against typed schema
  G->>A: allowed, blocked or approval-required
  G->>K: allowlisted action only
  K->>V: action result (not proof of recovery)
  V->>P: query post-action signals
  V->>A: verified or unresolved result
```

## Invariants and controls

- Restart, bounded scale-up, idle scale-down and conditional rollback are executable. Scale-down goes only to one pod, only when Prometheus shows five minutes of low CPU and traffic and 300 seconds have passed since the last action; a diagnosis cannot request it. No-op replica changes are blocked.
- The control lock covers only the final policy check and the action. Diagnosis and verification run outside it, and analysis overtaken by a reset or new release is discarded. Rollback requires a recent release and an explicitly recorded known-good image; organisation policy may require human approval or block it.
- The target must be exactly demo-app in the default namespace. The executor repeats target/action/replica checks and reads the current replica count before a live scale action.
- Scale is capped at four replicas. Policy cooldown timestamps survive control API restarts in data/policy_state.json. A cross-process file lock serializes policy checks and actions between the API and the monitor.
- Confidence below MIN_CONFIDENCE is not autonomous. A human approval recorded through the local dashboard is required; hard policy checks still apply.
- DRY_RUN=true is the default. Dry-run writes an execution intent to audit and deliberately skips recovery verification.
- The executor calls typed Kubernetes client APIs; it never constructs a shell command from a diagnosis.
- The monitor’s API call success does not imply recovery. Post-action checks use telemetry and can finish unresolved.
- Human approvals and policy decisions are appended to data/audit.jsonl with incident correlation IDs.

## Configuration

Copy .env.example to .env. Key limits are MIN_CONFIDENCE (at least 0.75), MAX_REPLICAS (at most 4), COOLDOWN_SECONDS (at least 120), MEMORY_LIMIT_BYTES (256 MiB), MEMORY_ALERT_RATIO (default 0.85 and capped at 0.90), CPU_LIMIT_CORES (0.5), target namespace/deployment, kube context, Prometheus URL, dry-run and audit/ground-truth paths. Environment settings can make these safety limits stricter, never weaker.

To enable LLM RCA, set `LLM_ENABLED=true` and `LLM_API_KEY`; provider/model defaults are in `.env.example`. You can override these for another OpenAI-compatible provider/model. The service sends only the incident packet and requires structured JSON. Invalid responses or request failures are recorded as rule-based fallback proposals. The policy engine remains the only authority for recovery; low-confidence proposals require approval. Keep API credentials in the ignored local `.env` file, never in source control. `POST /demo/diagnose` runs a synthetic packet through RCA and policy without needing Kubernetes or executing an action; `/docs` exposes it for a backend walkthrough.

## API

- GET /health: control API readiness and dry-run state.
- GET /: the web console, with its data and demo controls under /api/.
- POST /approve/{incident_id}: record approval and request the same policy-checked action.
- POST /demo/diagnose: run a synthetic incident through diagnosis and policy; executes nothing.

Deploying, injecting a fault, resetting, approving and changing the policy need the administrator token. The API has no user accounts; loopback binding is part of the local-demo security boundary.

