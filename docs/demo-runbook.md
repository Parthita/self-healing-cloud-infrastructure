# Presentation runbook

Story: a developer uploads a new version, it breaks, the system notices, explains why, rolls back and proves the service is up again.

## Before the day: turn on the AI analysis

Without this the diagnosis comes from built-in rules and the dashboard says so.

1. Create an API key at <https://openrouter.ai> (or use any OpenAI-compatible provider).
2. In `.env` set `LLM_ENABLED=true`, `LLM_API_KEY=<your key>`, `LLM_TIMEOUT_SECONDS=25` and `DRY_RUN=false`. Never commit `.env` or share the key.
3. Check it: `.\.venv\Scripts\python.exe -m selfheal.rca` should show `"diagnosis_source": "llm"`.
4. Restart the monitor and API windows.

The free route picks a model at random and can fail; the system then falls back to rules. Choosing a specific model in `LLM_MODEL` is steadier.

## 20 minutes before

1. Plug in the laptop, close heavy applications and run:
   `powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1`
2. Open <http://127.0.0.1:8501>. Press **Reset demo**. Wait for **SERVICE UP**.
3. Do one full rehearsal, then press **Reset demo** and wait two minutes (recovery cooldown).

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

## If something goes wrong

- **Dashboard error or "Prometheus is not reachable":** run the start script again; it restarts only what stopped.
- **Nothing is detected:** check that the monitor window is running.
- **"Cooldown active":** wait two minutes, or press **Reset demo**.
- **Analysis says built-in rules:** the LLM did not answer. Continue the demo and say that this is the designed fallback.
- **Always:** record a screen video of a successful rehearsal as a backup.

## Questions to expect

- *Does it fix the code?* No. It returns to the last healthy version; a developer fixes the bug.
- *Is detection done by machine learning?* Not in the live loop. Live detection uses thresholds. The ML models were evaluated offline on public data with weak results.
- *Can the AI do anything dangerous?* It can only return a proposal. Policy allows rollback only to a recorded healthy image of the demo app.
