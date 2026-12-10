# Presentation runbook

Story: a developer uploads a new version, it breaks, the system notices, explains why, rolls back and proves the service is up again.

## Before the day: turn on the AI analysis

Without this the diagnosis comes from built-in rules and the dashboard says so.

1. Create an API key at <https://openrouter.ai> (or use any OpenAI-compatible provider).
2. In `.env` put the key after `LLM_API_KEY=`. Also needed: `LLM_ENABLED=true`, `DECIDER_ENABLED=true`, `DRY_RUN=false`. Never commit `.env` or share the key.
3. Check it: `.\.venv\Scripts\python.exe -m selfheal.rca` should show `"diagnosis_source": "llm"`.
4. Check the second model: `.\.venv\Scripts\python.exe -m selfheal.decider` should show `'status': 'agrees'` or `'doubts'`, not `'unavailable'`.
5. Restart the monitor and API windows.

Analysis uses `meta/muse-ember-1.1:free`; `perplexity/pplx-decider-v1.3:free` gives a second opinion that can only hold an action back for approval. Free models have request limits, so do not rehearse repeatedly just before presenting. If a model does not answer, the system carries on with rules and policy.

## 20 minutes before

1. Plug in the laptop, close heavy applications and run:
   `powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1`
2. Open <http://127.0.0.1:8501>. Press **Reset demo**. Wait for **SERVICE UP**.
3. Do one full rehearsal, then press **Reset demo** and wait about 90 seconds.

## The demo (about 3 minutes)

| Step | You do | Audience sees | Say |
|---|---|---|---|
| 1 | Show the Live demo tab | Green SERVICE UP, steady traffic | "A service on Kubernetes with live user traffic." |
| 2 | Open `demo/releases/v2_broken.py` and point at `PRICING["INR"]` | The bug | "A developer adds pricing but forgets the config." |
| 3 | Upload that file, press **Build and deploy** | Code deployed (about 30 s) | "It passes health checks, so Kubernetes accepts it." |
| 4 | Wait, hands off | Red SERVICE FAILING, failed requests rise | "Real requests now fail." |
| 5 | Read the analysis card | Root cause, evidence with `KeyError: 'INR'` | "The AI only proposes. It cites evidence from the logs." |
| 6 | Point at policy and action | Allowed, rollback | "Fixed rules decide; the AI has no cluster access." |
| 7 | Wait about a minute | Verified healthy, green again | "Recovery is proven with new telemetry." |

Optional second act: upload `demo/releases/v1_working.py` to show a good release stays green.

## Five failures

Press **Reset demo** and wait about 90 seconds before each one. Times are from one test run each.

| Failure | How to trigger | Expected recovery | Detected | Verified healthy |
|---|---|---|---|---|
| Bad release | Upload `v2_broken.py` | Roll back | 12 s | 86 s |
| Memory leak | **Memory leak** button | Restart | 25 s | 43 s |
| Stuck database connections | button | Restart | 2 s (log warning) | 162 s |
| Traffic spike | button | Scale to 3 pods | 57 s | 98 s |
| All pods down | button | Scale to 2 pods | 2 s | 43 s |

The memory leak time was measured before verification waited 30 seconds after an action, so expect about a minute now. The stuck-connections run was delayed by a cooldown left over from the previous test, a reset bug that is fixed. The traffic spike takes longest to detect because CPU use is averaged over a minute.

A single crashed pod is restarted by Kubernetes itself. This system handles what Kubernetes does not: faults where the pod still looks fine, or where there are no pods.

## How the AI watches logs

1. Every 5 seconds the monitor reads the last minute of application logs and drops routine lines (health checks, successful requests).
2. A cheap pattern filter looks for warnings and errors. A match raises an alert even if no metric has crossed a threshold.
3. Only then does the LLM read the flagged lines with the metrics, name the cause and propose an action, or only warn.
4. The decision model and the policy rules check any action before it runs.

The LLM is not run on every log line: it would be slow, costly and rate-limited. This reads logs by polling the Kubernetes API. A larger system would stream them through Loki or a message queue into the same steps.

## If something goes wrong

- **Dashboard error or "Prometheus is not reachable":** run the start script again; it restarts only what stopped.
- **Nothing is detected:** check that the monitor window is running.
- **"Cooldown active":** wait two minutes, or press **Reset demo** and wait 90 seconds.
- **Analysis says built-in rules:** the LLM did not answer. Continue the demo and say that this is the designed fallback.
- **Always:** record a screen video of a successful rehearsal as a backup.

## Questions to expect

- *Does it fix the code?* No. It returns to the last healthy version; a developer fixes the bug.
- *Is detection done by machine learning?* Not in the live loop. Live detection uses thresholds. The ML models were evaluated offline on public data with weak results.
- *Can the AI do anything dangerous?* It can only return a proposal. Policy allows rollback only to a recorded healthy image of the demo app.
