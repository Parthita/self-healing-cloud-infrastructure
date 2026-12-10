# Project handoff: self-healing cloud infrastructure

Last updated 2026-12-11. Group B07. Presentation with a live demo on Saturday 2026-12-12.

## Where the code is

- Repository: `https://github.com/Parthita/self-healing-cloud-infrastructure`. Continue there; do not create a duplicate.
- Release rollback, web console, organisation policy, forecast, fault scenarios, and trial-report changes were merged through PR #1; GitHub `main` is at merge commit `18974c5`. This checkout is on `feature/release-rollback-demo` at that same commit. The local `main` ref is stale.
- The original handoff recorded 72 tests passing on the contributor machine. Ruff passes in this Fedora workspace. A local pytest rerun collected 72 tests and passed through `test_org_policy`; it then stalled on the API policy-write TestClient request, so the complete 72-test suite is not currently confirmed here. Recheck on the presentation machine.

## What works now

A local kind cluster runs one demo service with steady traffic. The monitor reads Prometheus metrics and pod logs every 5 seconds, then: detect, diagnose, check the policy gate, act, verify.

| Piece | State |
|---|---|
| Analysis | LLM `meta/muse-ember-1.1:free` through OpenRouter, with evidence checking and a rules fallback |
| Second opinion | `perplexity/pplx-decider-v1.3:free`. It can only hold an action for approval, never permit one |
| Policy gate | Built-in hard limits, plus an organisation policy set from the console or `/api/policy` |
| Prediction | Straight-line memory trend (`selfheal/forecast.py`), not a trained model. Warns, then the AI may restart early |
| Log alerts | A pattern filter flags warnings and errors; the LLM reads only the flagged window |
| Recovery actions | Restart, scale up, roll back to the last healthy demo image |
| Console | Web page at `http://127.0.0.1:8080`: live incident, policy gate, audit trail |
| Baseline | `MONITOR_MODE=reactive` (alerts only) and `python -m selfheal.trial_report` |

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

An approval-gated restart was also run end to end: policy held it, a token-authenticated approval released it, and the service was verified healthy.

### Not tried yet

- Uploading a file with **Build and deploy** on the new console (the same function works from the command line).
- **Save policy** on the new console (the API call behind it is tested).
- `scripts\start-demo.ps1` after a reboot (tested only with everything already running).
- A full reactive-baseline trial on the cluster.
- Repeated matched runs and a multi-trial statistical report.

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
| `POLICY_ADMIN_TOKEN` | Needed to save the policy or approve an action |
| `MONITOR_MODE` | `selfheal` or `reactive` |

Restart the API and monitor after changing `.env`. Policy changes made in the console need no restart.

## Gotchas

- Docker Desktop can crash at startup on leftover socket files. The start script renames `%LOCALAPPDATA%\Docker\run` and tries again.
- Closing a terminal that launched Docker Desktop can shut Docker down.
- After **Reset environment**, the monitor stays quiet for 75 seconds. Wait about 90 before the next failure.
- There is a 120-second cooldown between actions.
- The AI acts alone only at 75% confidence or higher; otherwise it asks for approval.
- Free models have request limits. If one does not answer, rules and policy carry on.
- The `demo-app` port-forward is not needed for the console. `selfheal.experiment` memory faults still use it, and it must be restarted after the pod is replaced.

## Be truthful in the presentation

- Live detection uses thresholds and log patterns, **not** the offline machine-learning models. Predict is a straight-line memory trend, not trained ML.
- Public benchmark results are poor: on AIOpsArena, Isolation Forest and the predictor flagged every normal test sample.
- A rollback returns to the previous version. It does not fix the code.
- Kubernetes already restarts a single crashed pod; do not claim that as this system's recovery.
- No RAG or incident history, no Loki or OpenTelemetry, no node-failure scenario, no multi-service application.
- The policy covers one organisation on one machine, with no user accounts.
- Do not report MTTD, MTTR, recovery rate or RCA accuracy from single runs.

## Next work

1. Rehearse bad-release upload → detection → policy → rollback → independent verification. Record a screen video.
2. Exercise the console policy-save and upload flows and `scripts/start-demo.ps1` after a clean restart; those paths are marked untried above.
3. Run a small matched reactive/self-healing experiment using the same fault/workload and save telemetry, ground truth, audit, and `selfheal.trial_report` output together.
4. Fix `label_future_failures` in `selfheal/dataset.py`: it also marks samples already inside a fault as prediction targets. Re-run the public benchmark after the fix.
5. Build live-compatible ML only after collecting more independent local trials. Current AIOpsArena-trained files do not match the local Prometheus feature schema, and the gradual-memory forecast is a straight-line trend, not machine learning.
6. Keep Loki, OpenTelemetry, node faults, RAG, and more complex ML outside the five-hour demo closeout unless the core demo and report are already verified.

## Data and research

- Published project-owned smoke dataset: `datasets/local-kubernetes/memory-leak-smoke/` (22 samples: 18 fault, 4 normal). Four samples are during injection; 14 remain fault-labeled afterward while memory is elevated. This is one trial, not training-scale data.
- In ignored local `data/`, `telemetry-local.csv` has one failed attempt plus one completed memory-leak attempt; it is not a broad multi-scenario dataset.
- Fault labels now run from injection until the service is healthy for three samples, or to the end of the trial.
- Benchmarks and reproduction commands: [docs/datasets.md](docs/datasets.md), [docs/experiments.md](docs/experiments.md), reports under `reports/`.
- Raw benchmark downloads are not committed: AIOpsArena states no license and GAIA's license statements conflict.
- Research summary: [docs/project-research-handoff.md](docs/project-research-handoff.md). Read it with [docs/demo-runbook.md](docs/demo-runbook.md) for the rollback demo and the one-off smoke-result caveats.
