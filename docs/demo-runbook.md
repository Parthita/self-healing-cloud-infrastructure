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
2. Open <http://127.0.0.1:8080>. Type the admin token (`POLICY_ADMIN_TOKEN` in `.env`) under **Operator access**; deploying, injecting faults and resetting need it. Keep the field on the page: reloading clears it. Press **Reset environment**. Wait for **Service operational**.
3. Do one full rehearsal, then press **Reset environment** and wait about 90 seconds.

## The demo (about 3 minutes)

| Step | You do | Audience sees | Say |
|---|---|---|---|
| 1 | Show the Incident monitor view | Green "Service operational" banner, steady traffic | "A service on Kubernetes with live user traffic." |
| 2 | Open `demo/releases/v2_broken.py` and point at `PRICING["INR"]` | The bug | "A developer adds pricing but forgets the config." |
| 3 | Upload that file, press **Build and deploy** | Code deployed (about 30 s) | "It passes health checks, so Kubernetes accepts it." |
| 4 | Wait, hands off | Red "Service degraded" banner, failed requests rise | "Real requests now fail." |
| 5 | Read the analysis card | Root cause, evidence with `KeyError: 'INR'` | "The AI only proposes. It cites evidence from the logs." |
| 6 | Point at policy and action | Allowed, rollback | "Fixed rules decide; the AI has no cluster access." |
| 7 | Wait about a minute | Verified healthy, green again | "Recovery is proven with new telemetry." |

Optional second act: upload `demo/releases/v1_working.py` to show a good release stays green.

## The storefront

Open <http://127.0.0.1:8081> beside the console. **Campus Store** is the application users see; it needs the backend for its catalogue. Put the two windows side by side.

| Fault | What the storefront shows |
|---|---|
| Bad release, service outage, connection pool exhaustion, memory leak | **Service temporarily unavailable**, for about 10 to 15 seconds, then online again |
| Gradual memory leak | Stays online: the restart happens before users are affected |
| Traffic surge | Stays online: requests slow down but do not fail |

To keep the outage on screen while you explain it, open **Recovery policy** first and set that action to **Requires approval**. The store stays unavailable until you approve. Set it back afterwards.

## Google Chat alerts

The system posts to one Google Chat space: a **Fault detected**, **Early warning** or **Approval required** message, then a **Service recovered** report in the same thread.

Set it up once:

1. In Google Chat, open the space, click its name, then **Apps and integrations**, then **Webhooks**, then **Add webhook**. (A work or school account is needed, and an administrator may have to allow webhooks.)
2. Copy the webhook URL into `.env` after `GCHAT_WEBHOOK_URL=`. Treat it like a password.
3. Test it: `.\.venv\Scripts\python.exe -m selfheal.notify` should print `sent`.
4. Restart the monitor and API windows.

The messages include the diagnosis and short log lines from the demo application, so use a space meant for this.

## Suggested code fix

After a bad release is rolled back, the AI reviews the withdrawn file and shows the likely bug with a proposed change under the incident, and posts it in the Chat thread. For `v2_broken.py` it points at the missing `INR` entry in `PRICING`.

Say it plainly: **it only suggests.** Nothing is edited or deployed. The edit is checked to match the file and to parse, but it is not tested, and values such as the price are placeholders a developer must confirm. The uploaded file is sent to the model provider.

## Failures

Press **Reset environment** and wait about 90 seconds before each one. Times are from one test run each.

| Failure | How to trigger | Expected recovery | Detected | Verified healthy |
|---|---|---|---|---|
| Gradual memory leak | **Gradual memory leak** | Warn, then restart early | 68 s (warning) | 161 s |
| Bad release | Upload `v2_broken.py` | Roll back | 12 s | 86 s |
| Memory leak | **Memory leak** | Restart | 25 s | 43 s |
| Stuck database connections | **Connection pool exhaustion** | Restart | 2 s (log warning) | 162 s |
| Traffic spike | **Traffic surge** | Scale to 3 pods | 57 s | 98 s |
| All pods down | **Service outage** | Scale to 2 pods | 2 s | 43 s |

The memory leak time was measured before verification waited 30 seconds after an action, so expect about a minute now. The stuck-connections run was delayed by a cooldown left over from the previous test, a reset bug that is fixed. The traffic spike takes longest to detect because CPU use is averaged over a minute.

About five minutes after a scale-out, once load has stayed low, the system scales back to one pod by itself.

A single crashed pod is restarted by Kubernetes itself. This system handles what Kubernetes does not: faults where the pod still looks fine, or where there are no pods.

## Prediction

**Gradual memory leak** shows the Predict stage. The monitor fits a straight line to the last two minutes of memory use and estimates the time left before the alert threshold. It warns within four minutes of the threshold and the AI proposes an early restart at 60 seconds or less. In the test run it warned with about 180 seconds to spare and restarted at 157 MiB, before the 218 MiB threshold.

Say this plainly: it is **trend forecasting, not machine learning**. It predicts only gradual memory growth, not bad releases, outages or traffic surges.

## How the AI watches logs

1. Every 5 seconds the monitor reads the last minute of application logs and drops routine lines (health checks, successful requests).
2. A cheap pattern filter looks for warnings and errors. A match raises an alert even if no metric has crossed a threshold.
3. Only then does the LLM read the flagged lines with the metrics, name the cause and propose an action, or only warn.
4. The decision model and the policy rules check any action before it runs.

The LLM is not run on every log line: it would be slow, costly and rate-limited. This reads logs by polling the Kubernetes API. A larger system would stream them through Loki or a message queue into the same steps.

## The organisation's policy gate

Open **Recovery policy** to choose, per action, whether it runs automatically, waits for a person or never runs, and to set the limits. Saving needs your name and the admin token, which is `POLICY_ADMIN_TOKEN` in `.env`. Every change is written to the audit trail.

The same through the backend:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/api/policy
```

`PUT /api/policy` takes `{"changed_by": "...", "policy": {...}}` with the header `X-Admin-Token`. The built-in limits cannot be loosened: confidence at least 75%, at most 4 pods, at least 120 seconds between actions.

Good moment for the demo: set **Roll back release** to **Requires approval**, upload the broken release, approve it on screen, then set it back.

This is one policy for one organisation on one machine. It has no user accounts or separate tenants.

## If something goes wrong

- **"Console unavailable" or "Prometheus cannot be reached":** run the start script again; it restarts only what stopped.
- **Nothing is detected:** check that the monitor window is running.
- **"Cooldown active":** wait two minutes, or press **Reset environment** and wait 90 seconds.
- **Analysis says built-in rules:** the LLM did not answer. Continue the demo and say that this is the designed fallback.
- **Always:** record a screen video of a successful rehearsal as a backup.

## Questions to expect

- *Does it fix the code?* No. It returns to the last healthy version; a developer fixes the bug.
- *Is detection done by machine learning?* Not in the live loop. Live detection uses thresholds. The ML models were evaluated offline on public data with weak results.
- *Can the AI do anything dangerous?* It can only return a proposal. Policy allows rollback only to a recorded healthy image of the demo app.
