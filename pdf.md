# Source brief for two project PDFs

## Instructions for the document-producing agent

Create **two separate, polished PDFs** from this brief. Do not invent results,
names, institutions, tools, data collection, or model capabilities. Keep the
technical report concise (about 6 pages) and the teammate guide practical (about
3 pages). Use A4 pages, a restrained academic style, readable body text, page
numbers, clear tables, and vector figures. Avoid stock art, decorative filler,
and unexplained acronyms. Use the diagrams and chart requirements below.

Save the outputs as:

1. `reports/technical-research-report.pdf`
2. `reports/team-demo-guide.pdf`

Use the report date **11 December 2026** and group identifier **Group B07**.
Do not invent author names, college names, or supervisor names. Cite the listed
primary research records by their supplied DOI/arXiv links. Do not use the
unverified 2026 references from the initial synopsis.

### Required figure instructions

- In the technical report, draw a flow diagram showing the **current live
  system**: Prometheus metrics + bounded Kubernetes pod-log tail -> threshold,
  log-pattern, and memory-trend signals -> bounded incident packet -> LLM
  diagnosis/action proposal (or rules fallback) -> deterministic policy and
  optional second opinion -> Kubernetes executor -> independent Prometheus
  verification -> JSONL audit. Add a side callout: **local Isolation Forest and
  Random Forest are offline only; the trained local artifacts are not wired to
  live recovery**.
- Include a local-label chart with 225 normal versus 92 fault-labeled rows, and
  a precision/recall chart for the three local baselines. Label the chart with
  the six-run/62-row test set and state that the metrics are exploratory.
- In the teammate guide, include a compact version of the pipeline flow and a
  numbered demo sequence. Make the synthetic dataset visually distinct from
  measured data.
- Charts must use the exact values below. Do not add extrapolated confidence
  intervals or imply statistical significance.

### Editorial and honesty rules

- Keep the measured local data, public benchmark data, and synthetic demo data
  in separate sections and separate chart series.
- Never call synthetic rows collected, measured, Kubernetes, or Chaos Mesh
  telemetry. The synthetic seven-day timeline is simulated.
- Chaos Mesh is **not installed or integrated** in the current build. The
  current injector is a project-owned Python scenario runner. Describe Chaos
  Mesh as a possible extension only.
- Do not call the current ML good, production-ready, or live-integrated. Do not
  call the small local dataset industry-scale. Report precision and recall
  together; the local Random Forest's high precision has low recall.
- Do not claim a measured reactive comparison, repeated recovery rate, RCA
  accuracy, or statistically reliable MTTD/MTTR. Scenario timings are
  one-off smoke runs.
- Replace the word “excuses” with **limitations and next steps**. Explain the
  real technical limitations without making up a justification.
- The LLM does not receive the entire CSV or every scrape. It receives a
  bounded incident packet only after the monitor detects a signal.
- The synthetic demo file is optional for charts/preprocessing demonstrations;
  it is not part of any reported model evaluation in this brief.

---

# PDF 1: Technical research report

## Cover

**AI-Powered Self-Healing Cloud Infrastructure**  
**Predictive Failure Signals, LLM-Assisted Diagnosis, and Policy-Governed
Recovery**

Technical research report  
Group B07 | 11 December 2026

## Abstract

This project implements a laptop-hosted Kubernetes prototype for bounded
incident response. Prometheus metrics and a short Kubernetes pod-log window
feed deterministic threshold and pattern checks. A memory-trend estimator can
warn about gradual growth. When a signal is detected, the monitor builds a
small incident packet and asks an OpenAI-compatible LLM for an evidence-backed
cause and proposed action. A deterministic policy layer checks the action
before a typed Kubernetes executor can restart, scale up (up to four pods;
scale-down is disabled except on manual reset), or conditionally roll back the
demo Deployment. Prometheus telemetry verifies recovery, and decisions are
written to an audit log.

The repository includes measured fault-injection data from a local `kind`
cluster, two public benchmark experiments, and a separately labeled synthetic
demo dataset. The local measured bundle contains 317 rows across 24 trials.
Offline local models were evaluated with experiment-level holdout, but their
results are weak and the trained local artifacts are not connected to live
recovery. The live prototype currently uses rules and a memory trend for
signals; ML integration remains future work after stronger validation.

**Keywords:** AIOps, Kubernetes, fault injection, anomaly detection, failure
prediction, LLM-assisted RCA, policy governance, self-healing systems.

## 1. Problem and objective

Kubernetes incidents often require operators to detect service degradation,
connect metrics and logs to a likely cause, choose a safe mitigation, and verify
that the service recovered. This project asks:

> Can a small, laptop-hosted system combine telemetry-based signals and
> evidence-bounded LLM diagnosis with deterministic policy checks to execute a
> limited Kubernetes recovery and verify its result?

The prototype focuses on an observable, reproducible demonstration rather
than production deployment. One demo application runs in a local `kind`
cluster. A project-owned Python injector creates bounded application faults;
Prometheus records metrics; and the monitor coordinates diagnosis, policy,
execution, verification, and audit.

## 2. Architecture and implementation

### Eight-stage flow

1. **Observe:** Prometheus queries CPU, working-set memory, pod restarts, HTTP
   request rate, 5xx rate, and p95 latency. The monitor can read a bounded tail
   of Kubernetes pod logs.
2. **Detect:** live triggers include zero available replicas, CPU near its
   configured limit, memory at or above 85% of its limit, pod restarts, HTTP
   5xx above threshold, high latency, and selected warning/error log patterns.
3. **Predict:** live code includes a short straight-line memory-growth
   forecast. This is a rule-based trend estimate, not a trained predictor.
   Local Random Forest predictions are currently offline because the compatible
   local artifacts are not wired into the live monitor. The checked-in/default
   model schema is from AIOpsArena and does not match local Prometheus metrics.
4. **Diagnose:** after a signal, the monitor sends a compact incident packet to
   the configured LLM. The packet contains current metrics and limits, anomaly
   reasons, at most 20 log lines, and relevant memory-trend or recent-release
   context. It does not send the full dataset or every scrape.
5. **Plan:** the LLM returns a schema-constrained proposal for `restart`,
   `scale`, `rollback`, or `none`, with cause, evidence, confidence, and
   rationale. Exact-evidence validation rejects citations absent from the
   supplied packet. If the LLM is disabled, unavailable, or invalid, rules
   provide a labeled fallback.
6. **Govern:** deterministic policy checks target and action allowlists,
   confidence, cooldown, replica bounds, rollback eligibility, and approval
   settings. Minimum confidence is 0.75; scale-up is capped at four replicas;
   actions have a 120-second minimum cooldown. A second-opinion model may
   question or hold an action; it cannot authorize an action that policy blocks.
7. **Execute:** the Kubernetes Python client acts only on the demo app in the
   configured namespace. Supported actions include restart, bounded scale-up
   (scale-down is disabled except on manual reset), and rollback to a recorded
   known-good image when an eligible recent release exists. Dry-run is the
   default.
8. **Verify, suggest, and audit:** after an action, the verifier waits 30 seconds
   to settle and checks new Prometheus signals such as successful `/work`
   traffic, 5xx rate, and memory. After a rollback, an asynchronous helper
   (`selfheal/suggest.py`) can request a syntax-checked unified diff for
   developer review without modifying or deploying code. Each decision stage is
   recorded in JSONL audit data, and optional Google Chat webhook alerts may be
   sent asynchronously.

The policy engine, not the LLM or ML model, is the authority that permits an
action. The LLM proposes; the typed executor applies only permitted operations.

### Current component status

| Component | Implemented behavior | Current research status |
|---|---|---|
| Local cluster and demo app | `kind`, `demo-app` Deployment (`168 MB` leak failure threshold), `storefront` (`Campus Store`), load generator | Laptop prototype; `demo-app` and `storefront` run on `127.0.0.1` |
| Observability | Prometheus metrics (`demo_requests_total`, `store_requests_total`) and bounded Kubernetes pod logs | No Loki, OpenTelemetry traces, or multi-service telemetry |
| Fault injection | Project-owned Python scenarios (`selfheal.scenarios`, `selfheal.faults`) with experiment IDs and labels | Chaos Mesh is not installed/integrated |
| Live detection | Thresholds and log patterns | Deterministic; not learned anomaly detection |
| Live prediction | Straight-line memory trend | Limited to gradual memory growth; not ML |
| LLM RCA/planning | JSON-shaped, evidence-bounded proposal with rules fallback, plus async post-rollback diff suggestion | Integration demonstrated; RCA accuracy not statistically evaluated |
| Governance/action | Policy, approvals, audit, restart/scale-up/conditional rollback | Bounded to `demo-app`; scale-down disabled; 85 unit/integration tests and `ruff` pass |
| Offline ML | Isolation Forest, logistic comparator, Random Forest | Evaluated offline; weak scores; not used by live recovery |

## 3. Data and experimental setup

### Dataset inventory

| Dataset | Size and labels | Role and limitation |
|---|---|---|
| Local `kind` fault trials | 317 measured rows, 24 completed trials: 225 normal and 92 fault-labeled. Four runs per each of five fault types and four controls. | Best match to the demo metrics. Only five trials record a reset, an 80-second settle, and healthy measured starting signals; 19 earlier runs may have carryover. |
| Separate local memory-leak smoke set | 22 measured rows from one run | Operational pipeline evidence; do not combine its single trial with the 24-run evaluation unless explicitly rebuilding a dataset. |
| AIOpsArena `single/case1` | 2,241 processed timestamp rows, 43 metrics, three source fault intervals; median cadence about 15 seconds | Offline benchmark. One case, different telemetry schema and domain. Raw/prepared files are not committed; rights and size caveats are documented. |
| GAIA Companion metric detection | 2,833,638 points across 279 time series; 22,144 anomalies (0.7815%); mostly five-minute cadence | Separate point-anomaly experiment, not Kubernetes near-term failure prediction. Processed data is not committed. |
| `demodata` synthetic replay | 9,418 generated rows across a simulated seven-day timeline, 30 generated fault episodes | UI/preprocessing demonstration only. Every row is marked `synthetic_simulation`; never count as measured data or model validation. |

The local bundle’s recorded fault timestamps span about 75 minutes, from
2026-12-10 22:59 UTC to 2026-12-11 00:14 UTC. This is not a week of measured
collection. The synthetic `demodata` timeline is separate and explicitly
simulated.

Local row labels are: memory leak 19; HTTP 5xx 32; memory pressure 14; pod
crash 15; traffic spike 12; normal 225. These are **rows**, not run counts.
There are four runs per injected fault type. Fault-impact labels can continue
after injection ends until the collector observes recovery.

The source schemas should not be concatenated as if interchangeable. AIOpsArena
has multivariate infrastructure/service metrics and incident intervals; GAIA
has per-series point labels; local rows encode demo-app telemetry and injected
fault classes. Feature units, cadence, and target meanings differ.

### Collection method

The Python experiment runner assigns a unique experiment ID, collects baseline,
fault, and recovery observations at a target five-second interval, and records
injector start/end timestamps in ground truth. The local bundle’s median
observed interval is 5.035 seconds. The collector queries Prometheus; it does
not synthesize measured values. Five of the 24 trials include reset/settle and
pretrial-health evidence. Dataset splitting groups rows by experiment ID to
avoid placing one run in both training and test sets, but that cannot remove
cross-run carryover from earlier sequential runs.

## 4. Machine-learning methods and results

### Local model design

Rolling features use mean, maximum, and slope over the preceding 12 samples for
the six local signals. Isolation Forest is fit on normal training rows. A
class-balanced logistic regression is an anomaly baseline. A class-balanced
Random Forest predicts whether a fault label occurs within the next three
samples, about 15 seconds at the observed cadence. The fixed seed-42 split
holds out complete experiment IDs: 18 training groups (255 rows) and six test
groups (62 rows).

### Local held-out metrics

| Model/task | Precision | Recall | F1 | False-positive rate | False alarms/hour |
|---|---:|---:|---:|---:|---:|
| Logistic anomaly baseline | 0.571 | 0.267 | 0.364 | 0.188 | 134.05 |
| Isolation Forest anomaly detector | 0.200 | 0.033 | 0.057 | 0.125 | 89.37 |
| Random Forest, next 3 samples | 0.800 | 0.216 | 0.340 | 0.080 | 57.20 |

The Random Forest achieves 0.800 precision (PR-AUC 0.741) on the six-run, 62-row
held-out test set, but its 0.216 recall means it misses most coming failures and
still produces 57.20 false alarms per hour. Additionally, `label_future_failures()`
in `selfheal/dataset.py` currently marks samples already inside a fault as
positive targets and must be fixed before retraining on local data. The low
recall and high false-alarm rates make these models unsuitable as autonomous
recovery triggers. The test set is small and comes from one fixed grouped split,
so scores are exploratory.

### Public benchmark findings

**AIOpsArena.** The selected case has 2,241 rows, 43 aggregated metrics, and
three event intervals. A chronological, purged split is used because this is a
single case. At the evaluated thresholds, Isolation Forest and the future
failure Random Forest each had 1.0 recall but also 1.0 false-positive rate
(precision 0.045 and 0.057 respectively). Logistic regression had 0.076
precision, 0.500 recall, and 0.284 false-positive rate. These are poor alert
operating points; the models flag too many normal samples.

**GAIA.** This is a point-anomaly task with 0.7815% anomalies, grouped by
source series (209 train series, 70 test series). Logistic regression achieved
0.00883 precision and 0.9942 recall but a 0.9023 false-positive rate.
Isolation Forest achieved 0.00079 precision, 0.00885 recall, and 0.09084
false-positive rate. It misses nearly all anomalies. The result does not mean
GAIA is inherently a bad dataset; this task and its univariate series do not
directly match Kubernetes failure prediction, and these first-pass operating
thresholds perform poorly.

### Interpretation

The public experiments taught us that a large row count does not guarantee a
useful model. The sources have different labels, features, cadences, and
domains. GAIA’s millions of correlated points are not millions of independent
incident examples. AIOpsArena’s single selected case is not a diverse local
cluster training set. The local dataset is better aligned with the prototype,
but it is still too small and partly sequential for a reliable predictor.
Threshold selection, feature normalization, time-series context, and repeated
independent trials need more work. The three datasets remain separate in the
reported evaluations.

## 5. Live pipeline evidence

One recorded local memory-leak recovery reached about 252 MB working-set
memory. The LLM proposed a restart; the secondary review agreed; deterministic
policy allowed it; the Kubernetes executor restarted the demo Deployment; and
new telemetry verified a healthy result. This is evidence that the path can
complete, not a repeated success-rate estimate.

The team handoff records single smoke timings for gradual leak (warning at 68
seconds, healthy at 161), bad release (detected at 12, healthy at 86), memory
leak (25, 43), stuck connections (2, 162), traffic spike (57, 98), and all
pods down (2, 43). These are one-off demonstrations, not a matched benchmark;
per-trial raw telemetry/audit bundles are not all committed. Do not aggregate
them into an asserted recovery rate or MTTD/MTTR result. Similarly,
`reports/trial-comparison.json` (from `selfheal.trial_report`) currently holds
only two `memory-leak` trials (`selfheal` versus `selfheal_dry_run`) and zero
`reactive` baseline trials, so a matched reactive comparison is not yet
measured.

## 6. Limitations and next work

- Local ML is evaluated offline, not used by the live controller. The live
  control loop uses thresholds, log patterns, and a memory trend.
- Local data contains 24 runs and 317 rows; reset evidence exists for five
  trials. It is not industry-scale data and does not establish generalization.
- AIOpsArena and GAIA are evaluated separately. They are not silently merged
  into local Kubernetes training.
- `demodata` is generated simulation, not a collection result and not included
  in the model metrics.
- Chaos Mesh is not installed. Faults currently come from a bounded
  project-owned Python runner.
- No Loki/OpenTelemetry traces, RAG incident history, multi-service workload,
  or node-fault experiments are implemented.
- No matched reactive-versus-self-healing study or statistically supported RCA
  accuracy is available.

### Proposed seven-day collection and validation plan

This is a **future plan**, not completed work. Target ten independent runs for
each of five faults plus ten normal controls (60 runs total). Reset and settle
the workload between trials, randomize scenario order where practical, and
retain each run’s telemetry, injector ground truth, and audit trail. This plan
targets more independent trials; it does not promise 100,000 rows.

| Day | Planned work |
|---|---|
| 1 | Freeze collector/configuration, verify healthy baselines and run IDs, define fault durations and recovery criteria. |
| 2-4 | Collect reset-separated repetitions across memory leak, HTTP 5xx, memory pressure, pod crash, traffic spike, and normal controls. |
| 5 | Run matched reactive and self-healing trials with the same faults/workload; preserve telemetry and action timestamps. |
| 6 | Compare rules, Isolation Forest, logistic baseline, and Random Forest. Split by whole run; tune thresholds only on training/validation groups. |
| 7 | Reproduce reports, inspect false alarms and missed faults, archive model schema/manifest, update limitations and final conclusions. |

Proceed with local model integration only if repeated group-held-out evaluation
supports a useful operating point. Until then keep ML advisory/offline and
policy as the sole action gate.

## References

1. F. T. Liu, K. M. Ting, and Z.-H. Zhou, “Isolation Forest,” *IEEE ICDM*,
   2008. DOI: https://doi.org/10.1109/ICDM.2008.17
2. T. Ahmed et al., “Recommending Root-Cause and Mitigation Steps for Cloud
   Incidents using Large Language Models,” 2023.
   https://arxiv.org/abs/2301.03797
3. Z. Wang et al., “RCAgent: Cloud Root Cause Analysis by Autonomous Agents
   with Tool-Augmented Large Language Models,” 2023.
   https://arxiv.org/abs/2310.16340
4. M. Shetty et al., “Building AI Agents for Autonomous Clouds: Challenges and
   Design Principles,” 2024. https://arxiv.org/abs/2407.12165
5. Y. Chen et al., “AIOpsLab: A Holistic Framework to Evaluate AI Agents for
   Enabling Autonomous Clouds,” 2025. https://arxiv.org/abs/2501.06706
6. AIOpsArena dataset repository: https://github.com/AIOpsArena/dataset
7. GAIA dataset repository: https://github.com/CloudWise-OpenSource/GAIA-DataSet
8. Chaos Mesh documentation (future integration reference):
   https://chaos-mesh.org/docs/

---

# PDF 2: Teammate demo and handoff guide

## Cover and purpose

**Self-Healing Cloud Infrastructure: Demo Runbook**  
Group B07 | 11 December 2026

This guide explains how to start the laptop demo, what the audience should
see, what each component does, and how to describe unfinished ML work
accurately.

## One-minute project description

The system runs a demo application on local Kubernetes. Prometheus and
Kubernetes logs provide evidence. Live thresholds, log patterns, and a simple
memory trend detect configured signals. The LLM receives a compact incident
packet and proposes a cause/action. Deterministic policy checks that proposal;
an allowlisted Kubernetes executor may act; Prometheus verifies recovery; the
console shows the incident and audit trail. The trained ML models are currently
offline experiments and do not trigger live recovery.

## What is ready and what is not

| Item | State for the demo |
|---|---|
| Local `kind` cluster, `demo-app`, `storefront`, load generator | Implemented; start script expects existing cluster containers |
| Prometheus, incident console, and Campus Store | Implemented; console at `http://127.0.0.1:8080`, storefront at `http://127.0.0.1:8081` |
| Python fault-injection controls | Implemented for selected app-level scenarios |
| LLM diagnosis proposal | Implemented when provider is configured/available; evidence packet is bounded; rules fallback is visible |
| Policy, approval path, execution, audit, verification | Implemented and exercised in one-off scenarios |
| Offline ML | Isolation Forest and Random Forest evaluated; local metrics weak; local models not wired to the live monitor |
| Chaos Mesh | Not installed or integrated |
| Longer research collection | Planned; current local bundle is 317 rows from 24 runs |

Use “prototype demonstrated on selected runs,” not “production-ready” or
“reliably heals any outage.”

## Before the presentation

### 1. Check the local `.env`

Do not display or share secrets. Required settings for a real AI/action demo:

```dotenv
LLM_ENABLED=true
LLM_API_KEY=<stored locally; never paste into slides or commit>
DECIDER_ENABLED=true
DRY_RUN=false
MONITOR_MODE=selfheal
```

The free provider route can be rate-limited or unavailable. If it falls back to
rules, the dashboard labels the source. Do not call a fallback result an LLM
result.

### 2. Preflight the model provider

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m selfheal.rca
.\.venv\Scripts\python.exe -m selfheal.decider
```

The first command sends a small example incident to the configured RCA route;
look for `diagnosis_source: llm`. The second checks the optional review route;
look for `agrees` or `doubts`, not `unavailable`. These checks verify the
provider integration; they are not a live incident or accuracy evaluation.

### 3. Start the laptop services

Open PowerShell at the repository root and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
```

The script starts the existing kind cluster containers, waits for the app,
load generator, and monitoring pods, then starts the Prometheus port-forward,
control API, and monitor. Wait for it to finish and allow about one minute for
metrics to populate. Open:

```text
http://127.0.0.1:8080
http://127.0.0.1:8081
```

For an API health check in a second PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health | Format-List
```

Expect `status: ok`. Confirm locally that `llm_configured` is true and
`dry_run` is false before attempting an actual recovery. Do not put tokens in
this guide.

### 4. Reset and rehearse

In the console, press **Reset environment** and wait until the service is
operational. After reset, the monitor has a 75-second quiet period; wait about
90 seconds before injecting another fault. Do one rehearsal, then reset again.
Actions have a 120-second cooldown.

## Three-minute live demo

Use the **Memory leak** button, which exercises the already demonstrated
restart path. Do not rely on the browser upload flow unless the team has
rehearsed it on the presentation laptop; handoff notes previously marked that
path untried.

| Time | Presenter action | What the teacher should see/say |
|---|---|---|
| 0:00-0:30 | Open the incident monitor on a healthy service. | “This is one local Kubernetes workload with Prometheus metrics and steady test traffic.” |
| 0:30 | Click **Memory leak** under Fault injection. | A bounded scenario runs inside the load-generator pod and sends repeated allocation requests to the demo app. |
| 0:30-1:15 | Wait for a signal; show the incident and evidence. | Memory rises toward the configured limit; the monitor records metric/log reasons. It does not send every scrape to the LLM. |
| 1:15-1:45 | Show the diagnosis and its source. | The compact packet contains current metric values, limits, signal reasons, and at most 20 recent log lines. Show `LLM` only if the diagnosis source says `llm`; otherwise say rules fallback. |
| 1:45-2:00 | Show policy and action. | The LLM proposes; deterministic policy checks confidence, target, action, cooldown, and approval. The LLM has no Kubernetes credentials. |
| 2:00-2:45 | Show execution and verification. | The executor restarts only the demo app; verifier checks fresh Prometheus observations. One recorded run returned healthy; exact timing can vary. |
| 2:45-3:00 | Open the audit view. | Every stage is timestamped. Finish by stating that offline ML is being evaluated separately. |

Afterward press **Reset environment** and wait 90 seconds before any second
scenario.

### Manual fallback for the memory leak

The dashboard scenario uses the load-generator pod and does not require an app
port-forward. If the dashboard injector fails, use two terminals. In terminal
one:

```powershell
kubectl --context kind-selfheal port-forward svc/demo-app 8000:8000
```

In terminal two:

```powershell
.\.venv\Scripts\python.exe -m selfheal.faults memory-leak --duration 45
```

The second command injects a labeled fault; keep the monitor running in
`selfheal` mode. Do not use `MONITOR_MODE=reactive` for the healing demo: that
mode is alert-only and intentionally does not diagnose or execute recovery.

## ML portion: present separately from live recovery

Show the local bundle’s `model-evaluation.json` and `manifest.json`:

```text
datasets/local-kubernetes/dec11-live-trials/manifest.json
datasets/local-kubernetes/dec11-live-trials/model-evaluation.json
```

Say that the local evaluation uses an experiment-group holdout (18 train
runs, six test runs, 62 test rows). The Random Forest has 0.800 precision but
0.216 recall (F1 0.340, false-positive rate 0.080); it misses most coming
failures. Isolation Forest recall is 0.033.
These are preliminary results, and neither local fitted model currently
controls the live loop. The live demo’s “predict” element is a straight-line
memory trend, not the trained model.

The two online/public datasets are distinct experiments. AIOpsArena’s selected
case has 2,241 rows but a different service/metric schema; current alert
thresholds produced many false positives. GAIA has 2.83 million points but
mostly single-metric point-anomaly labels at about five-minute cadence; it is
not Kubernetes failure-prediction data. The correct lesson is domain and label
mismatch plus weak first-pass results—not that either source is intrinsically
bad.

### Synthetic data disclosure

`datasets/synthetic-demo/demodata.csv` contains 9,418 simulated rows across a
seven-day replay timeline and 30 simulated fault episodes. Every row says
`data_origin=synthetic_simulation` and `is_synthetic=true`. It can demonstrate
charts or preprocessing only. It is not measured cluster telemetry, not
Chaos Mesh output, and not included in the reported ML scores.

Optional regeneration command:

```powershell
python scripts\generate_synthetic_demo.py --output datasets\synthetic-demo\demodata.csv --rows 9418 --days 7 --seed 42
```

## Likely questions and accurate answers

**How do you know the fault happened?** Prometheus records the affected
metrics; the monitor observes thresholds/trends and a bounded Kubernetes log
tail. The injector also records a scenario label and timestamps.

**Do you send all telemetry to an LLM?** No. The monitor calls the LLM only
after a signal and sends a compact incident packet with selected metrics,
reasons, relevant context, and at most 20 log lines.

**Does the LLM execute commands?** No. It returns a typed proposal. Policy and
the Kubernetes executor control action.

**Is ML making the recovery decision?** Not in the current live path. Local
Isolation Forest and Random Forest are evaluated offline. Live triggers use
rules and memory-trend forecasting; ML integration is planned only after
better validation.

**Why did you not use Chaos Mesh?** It was planned but is not integrated in
this build. The current prototype uses a small Python injector that records
scenario IDs and ground-truth times for the demo workload. Chaos Mesh could be
added to broaden pod/network/stress experiments, but the current results are
not from Chaos Mesh.

**Is this production-ready?** No. It is a bounded, local proof of concept.
It lacks repeated matched baseline trials, broad services, Loki/trace data,
and model validation sufficient for production decisions.

**What data do you have?** The primary local bundle has 317 measured rows
across 24 completed trials (225 normal, 92 fault-labeled). There is also a
separate 22-row smoke dataset. Public and synthetic datasets are reported
separately.

## Proposed next seven days

This schedule is future work, not a claim that seven days of collection has
already happened:

1. Verify and freeze the collector, labels, healthy reset, and run manifest.
2. Collect reset-separated memory-leak and HTTP 5xx repetitions plus controls.
3. Collect reset-separated memory-pressure and pod-fault repetitions.
4. Collect traffic-spike repetitions; audit labels and failed runs.
5. Run matched reactive/self-healing trials with identical workload/faults.
6. Compare baselines and models with whole-run holdout; tune only on validation.
7. Reproduce metrics, record false positives/misses, and update the report.

Target run counts must be chosen based on available time and recovery duration;
do not promise a particular row total before actual collection.

## Source references for both PDFs

- Liu, Ting, Zhou. “Isolation Forest.” IEEE ICDM 2008.
  https://doi.org/10.1109/ICDM.2008.17
- Ahmed et al. “Recommending Root-Cause and Mitigation Steps for Cloud
  Incidents using Large Language Models.” 2023.
  https://arxiv.org/abs/2301.03797
- Wang et al. “RCAgent: Cloud Root Cause Analysis by Autonomous Agents with
  Tool-Augmented Large Language Models.” 2023.
  https://arxiv.org/abs/2310.16340
- Shetty et al. “Building AI Agents for Autonomous Clouds: Challenges and
  Design Principles.” 2024. https://arxiv.org/abs/2407.12165
- Chen et al. “AIOpsLab: A Holistic Framework to Evaluate AI Agents for
  Enabling Autonomous Clouds.” 2025. https://arxiv.org/abs/2501.06706
- AIOpsArena dataset: https://github.com/AIOpsArena/dataset
- GAIA dataset: https://github.com/CloudWise-OpenSource/GAIA-DataSet
- Chaos Mesh docs: https://chaos-mesh.org/docs/

