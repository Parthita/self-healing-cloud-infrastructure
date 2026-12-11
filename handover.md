# Project handoff: self-healing cloud infrastructure

Last updated 2026-12-11. Group B07. Presentation with a live demo on Saturday 2026-12-12.

## Where the code is

- Repository: `https://github.com/Parthita/self-healing-cloud-infrastructure`. Continue there; do not create a duplicate.
- Release rollback, web console, organisation policy, forecast, fault scenarios, and trial-report changes were merged through PR #1; GitHub `main` is at merge commit `18974c5`. The shareable `feature/release-rollback-demo` branch contains the expanded local dataset and latest handoff. Continue from that branch; the local `main` ref is stale.
- The full test suite (112 tests) and Ruff pass on the Windows presentation machine. The start-script tests are skipped on other systems.

## What works now

A local kind cluster runs one demo service with steady traffic. The monitor reads Prometheus metrics and pod logs every 5 seconds, then: detect, diagnose, check the policy gate, act, verify.

| Piece | State |
|---|---|
| Analysis | LLM `meta/muse-ember-1.1:free` through OpenRouter, with evidence checking and a rules fallback |
| Second opinion | `perplexity/pplx-decider-v1.3:free`. It can only hold an action for approval, never permit one |
| Policy gate | Built-in hard limits, plus an organisation policy set from the console or `/api/policy` |
| Prediction | Straight-line memory trend (`selfheal/forecast.py`), not a trained model. Warns, then the AI may restart early |
| Model warning | Logistic regression trained on public RCAEval data (`selfheal/anomaly.py`). Console warning only; see the README for what it catches and misses |
| Failure estimate | Decision model asked while requests still succeed and something is flagged (`selfheal/risk.py`). Advice only; see the README for the replay results |
| Log alerts | A pattern filter flags warnings and errors; the LLM reads only the flagged window |
| Recovery actions | Restart, scale up, scale back to one idle pod, roll back to the last healthy demo image |
| Console | Web page at `http://127.0.0.1:8080`: live incident, policy gate, audit trail |
| Baseline | `MONITOR_MODE=reactive` (alerts only) and `python -m selfheal.trial_report` |
| Offline ML | Isolation Forest and Random Forest fit on AIOpsArena and separately evaluated on local Prometheus features; neither predictor currently drives live recovery |

### Failures tested on the cluster

One run each, with the AI choosing the action. These are smoke tests, not research results.

| Failure | Recovery | Detected | Verified healthy |
|---|---|---|---|
| Gradual memory leak | Early restart on forecast | 68 s (warning) | 161 s |
| Bad release (`demo/releases/v2_broken.py`) | Roll back | 12 s | 86 s |
| Memory leak | Restart | 25 s | 43 s |
| Stuck database connections | Restart | 2 s | 162 s |
| Traffic spike | Scale to 3 pods | 57 s | 98 s |
| All pods down | Scale to 2 pods | 2 s | 43 s |

The memory-leak run predates the 30-second wait before verification. The stuck-connections run was delayed by a cooldown reset bug that is now fixed. Rerun both for current times.

These are one-off smoke measurements, not repeated experiments. Their per-trial telemetry/audit bundle is not committed, so do not report them as statistical results.

### Expanded local dataset (2026-12-11)

Twenty-four bounded runs were collected from the local kind cluster at about five-second intervals: four runs in each of five fault scenarios and four no-injection controls. The shareable bundle is `datasets/local-kubernetes/dec11-live-trials/`.

| Scenario | Runs | Rows | Label counts |
|---|---:|---:|---:|
| No-injection control | 4 | 105 | 105 normal |
| Memory leak | 4 | 46 | 19 fault |
| HTTP 5xx | 4 | 46 | 32 fault |
| Memory pressure | 4 | 42 | 14 fault |
| Pod crash | 4 | 40 | 15 fault |
| Traffic spike | 4 | 38 | 12 fault |
| **Total** | **24** | **317** | **225 normal, 92 fault** |

Five runs (one control plus one for each of HTTP 5xx, memory pressure, pod crash, and traffic spike) were collected after an explicit Kubernetes reset, an 80-second settle, and a healthy measured baseline. Their pretrial metrics are recorded in ground truth. Nineteen earlier runs may retain cross-run state. The completed memory-leak cycle has a committed sanitized audit excerpt: at 252,383,232 bytes, the LLM proposed restart, the independent review agreed, policy allowed it, Kubernetes executed it, and verification returned healthy. See `pipeline-evidence.json` in the dataset bundle.

Three local ML baselines were fit on 18 run IDs and evaluated on six held-out IDs (62 samples). Logistic anomaly detection measured 0.571 precision, 0.267 recall, and 0.188 false-positive rate; Isolation Forest measured 0.200 precision, 0.033 recall, and 0.125 false-positive rate; the Random Forest 15-second failure predictor, scored on the 32 test rows outside a fault, measured 0.857 precision, 0.462 recall, and 0.053 false-positive rate. These are results from one small split, not stable estimates. The models are not wired into live recovery; the current live controller still uses deterministic thresholds and a linear memory trend before LLM diagnosis and policy.

An approval-gated restart was also run end to end: policy held it, a token-authenticated approval released it, and the service was verified healthy.

### Checked on 11 December (AI models and Google Chat switched off)

- `scripts\start-demo.ps1` with Docker Desktop stopped: everything came up in about 80 seconds.
- The same with the cluster containers stopped too **failed**: Docker crashed on a leftover `%LOCALAPPDATA%\docker-secrets-engine\engine.sock`. The script now moves that folder aside, and a repeat from the same stopped state then brought everything up.
- **Build and deploy** in the console with `v2_broken.py`: refused without the token, then deployed, rolled back by the rules and verified healthy.
- **Save policy** in the console: a wrong token refused, a correct one saved. A held scale-out was then approved on screen.
- Automatic scale-down from two pods to one, about five minutes after the scale-out, verified healthy.

### Not tried yet

- The start script after a full Windows restart.
- The above with the AI models and Google Chat switched on.
- A full reactive-baseline trial on the cluster.
- Matched reactive/self-healing runs with the same fault and workload.

## Storefront (added 2026-12-11)

**Campus Store** (`demo-app/storefront.py`, `deploy/storefront.yaml`) is the user-facing page at `http://127.0.0.1:8081`. The console's request chart now counts failures there, so an outage shows as failed requests. The load generator sends its traffic through it.

The backend now fails requests once 168 MB has leaked. Rebuild with `scripts/build-demo-image.sh`, then apply `deploy/storefront.yaml` and `deploy/loadgen.yaml`. Timings in the table above were measured before this change.

In tests on this machine the store was unavailable for about 10 to 15 seconds for bad release, outage, connection exhaustion and memory leak.

## Start the demo (Windows)

Needs Docker Desktop, `kubectl`, and the existing `selfheal` kind cluster. `kind` and `helm` are in the ignored `.tools\bin`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
```

Open `http://127.0.0.1:8080`. Follow [docs/demo-runbook.md](docs/demo-runbook.md) for the script, timings and fallbacks.

On another machine: create `.venv` with `uv sync --frozen --extra dev`, then run `scripts/create-cluster.sh`, `scripts/install-observability.sh` and `scripts/build-demo-image.sh` (Git Bash on Windows, `CONTAINER_PROVIDER=podman` on Fedora), and apply `deploy/demo-app.yaml`, `deploy/servicemonitor.yaml` and `deploy/loadgen.yaml`.

## Settings

Copy `.env.example` to `.env`. It is ignored by Git; never commit it or share keys.

| Setting | Use |
|---|---|
| `LLM_ENABLED`, `LLM_API_KEY` | Turn on AI analysis with your own OpenRouter key |
| `DECIDER_ENABLED` | Turn on the second opinion (uses the same key) |
| `DRY_RUN` | `true` by default; `false` lets actions change the cluster |
| `POLICY_ADMIN_TOKEN` | Needed to deploy, inject a fault, reset, approve an action or save the policy |
| `MONITOR_MODE` | `selfheal` or `reactive` |

Restart the API and monitor after changing `.env`. Policy changes made in the console need no restart.

## Gotchas

- Docker Desktop can crash at startup on leftover socket files. The start script renames `%LOCALAPPDATA%\Docker\run` and `%LOCALAPPDATA%\docker-secrets-engine` before starting it. If an error dialog is open, choose Quit and run the script again.
- Closing a terminal that launched Docker Desktop can shut Docker down.
- After **Reset environment**, the monitor stays quiet for 75 seconds. Wait about 90 before the next failure.
- There is a 120-second cooldown between actions.
- The AI acts alone only at 75% confidence or higher; otherwise it asks for approval.
- Free models have request limits. If one does not answer, rules and policy carry on.
- The `demo-app` port-forward is not needed for the console. `selfheal.experiment` memory faults still use it, and it must be restarted after the pod is replaced.

## Be truthful in the presentation

- Incidents come from thresholds and log patterns. The RCAEval model only warns; the older local models are offline only. Predict is a straight-line memory trend, not trained ML.
- Public benchmark results are poor: on AIOpsArena, Isolation Forest and the predictor flagged every normal test sample.
- A rollback returns to the previous version. It does not fix the code.
- Kubernetes already restarts a single crashed pod; do not claim that as this system's recovery.
- No RAG or incident history, no Loki or OpenTelemetry, no node-failure scenario, no multi-service application.
- The policy covers one organisation on one machine, with no user accounts.
- Do not report MTTD, MTTR, recovery rate or RCA accuracy from single runs.

## Next work

1. Rehearse bad-release upload → detection → policy → rollback → independent verification. Record a screen video.
2. Run `scripts/start-demo.ps1` once after a full Windows restart.
3. Run a small matched reactive/self-healing experiment using the same fault/workload and save telemetry, ground truth, audit, and `selfheal.trial_report` output together.
4. Collect additional repeated and matched reactive/self-healing local trials before treating this dataset or its ML scores as reliable. The current live controller still uses thresholds and a straight-line memory trend; neither the public nor local fitted model drives recovery.
5. Keep Loki, OpenTelemetry, node faults, RAG, and more complex ML outside the five-hour demo closeout unless the core demo and report are already verified.

## Data and research

- Published project-owned datasets: `datasets/local-kubernetes/memory-leak-smoke/` (22 samples from one memory-leak run) and `datasets/local-kubernetes/dec11-live-trials/` (317 samples across 24 runs, five fault scenarios, and four no-injection controls). The latter includes ground truth, grouped model evaluation, a manifest, and sanitized end-to-end audit evidence. Together they contain 339 measured local rows, still a controlled prototype dataset rather than industry-scale data.
- Raw experiment files under ignored local `data/` include failed attempts; the package script filters them out using completed ground-truth status.
- Fault labels now run from injection until the service is healthy for three samples, or to the end of the trial.
- Public benchmark data: ignored local processed files contain 2,241 AIOpsArena rows and 2,833,638 GAIA point-anomaly rows. The sources and their rights caveats, fit/evaluation commands, and reports are in [docs/datasets.md](docs/datasets.md) and [docs/experiments.md](docs/experiments.md). Do not commit those large public files.
- Raw benchmark downloads are not committed: AIOpsArena states no license and GAIA's license statements conflict.
- Research summary: [docs/project-research-handoff.md](docs/project-research-handoff.md). Read it with [docs/demo-runbook.md](docs/demo-runbook.md) for the rollback demo and the one-off smoke-result caveats.
