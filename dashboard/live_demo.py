"""The presentation view: upload a release, watch it fail, be diagnosed and recover."""
import json
import time
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from selfheal import release, scenarios
from selfheal.config import AUDIT_PATH, PROMETHEUS_URL

LOCAL_TZ = "Asia/Kolkata"
SERIES = {
    "Successful requests/s": 'sum(rate(demo_requests_total{route="/work",status=~"2.."}[30s]))',
    "Failed requests/s": 'sum(rate(demo_requests_total{route="/work",status=~"5.."}[30s]))',
}


def _history(seconds: int = 600) -> pd.DataFrame:
    now = time.time()
    columns = {}
    for name, query in SERIES.items():
        response = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={"query": query, "start": now - seconds, "end": now, "step": 5},
            timeout=5,
        )
        response.raise_for_status()
        result = response.json()["data"]["result"]
        values = result[0]["values"] if result else []
        columns[name] = pd.Series({pd.to_datetime(t, unit="s", utc=True).tz_convert(LOCAL_TZ).tz_localize(None): float(v) for t, v in values}, dtype=float)
    return pd.DataFrame(columns).fillna(0)


def _events_since_release() -> list[dict]:
    path = Path(AUDIT_PATH)
    if not path.exists():
        return []
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    starts = [i for i, event in enumerate(events) if event["event_type"] in {"release_deployed", "fault_injected", "demo_reset"}]
    if not starts or events[starts[-1]]["event_type"] == "demo_reset":
        return []
    return events[starts[-1]:]


def _clock(event: dict) -> str:
    return pd.to_datetime(event["timestamp"]).tz_convert(LOCAL_TZ).strftime("%H:%M:%S")


def _timeline() -> None:
    events = _events_since_release()
    if not events:
        st.info("Upload a release or inject a failure. The story of the incident will appear here.")
        return
    deployed = events[0]
    if deployed["event_type"] == "fault_injected":
        st.warning(f"**1. Failure injected** · {_clock(deployed)} · {deployed['details']['title']}")
    else:
        st.success(f"**1. Code deployed** · {_clock(deployed)} · {deployed['details']['filename']} → {deployed['details']['current_image']}")

    # Follow the incident that led to an action; until then, the newest one.
    acted = next((e["details"]["incident_id"] for e in events if e["event_type"] == "execution"), None)
    detected = [e for e in events if e["event_type"] == "incident_detected"]
    incident_id = acted or (detected[-1]["details"]["incident_id"] if detected else None)
    if incident_id is None:
        st.info("Watching. No failure detected so far.")
        return
    stage = {e["event_type"]: e for e in events if e["details"].get("incident_id") == incident_id}

    if "incident_detected" in stage:
        event = stage["incident_detected"]
        st.error(f"**2. Failure detected** · {_clock(event)} · " + "; ".join(event["details"]["anomaly_reasons"]))
    if "diagnosis" in stage:
        event, detail = stage["diagnosis"], stage["diagnosis"]["details"]
        who = f"LLM ({detail['model']})" if detail["source"] == "llm" else "Built-in rules (no LLM answer)"
        with st.container(border=True):
            st.markdown(f"**3. Analysis by {who}** · {_clock(event)} · confidence {detail['confidence']:.0%}")
            st.markdown(f"**Root cause:** {detail['cause']}")
            st.markdown(f"**Proposed action:** `{detail['action']}`. {detail['rationale']}")
            st.code("\n".join(detail["evidence"]), language=None)
    if "decision_review" in stage:
        event, detail = stage["decision_review"], stage["decision_review"]["details"]
        if detail["status"] == "unavailable":
            st.info(f"**Second opinion** · {_clock(event)} · decision model unavailable ({detail['error']}); policy alone decides")
        else:
            st.info(f"**Second opinion** · {_clock(event)} · {detail['model']} {detail['status']}: "
                    f"{detail['probability']:.0%} that the action is justified")
    if "policy_decision" in stage:
        event, detail = stage["policy_decision"], stage["policy_decision"]["details"]
        verdict = "Allowed" if detail["allowed"] else "Needs approval" if detail["requires_approval"] else "Blocked"
        st.warning(f"**4. Policy check** · {_clock(event)} · {verdict}: {detail['reason']}")
    if "execution" in stage:
        event, detail = stage["execution"], stage["execution"]["details"]
        what = "simulated (dry run)" if detail["dry_run"] else detail.get("image") or (f"to {detail['replicas']} pods" if detail.get("replicas") else "")
        st.warning(f"**5. Recovery action** · {_clock(event)} · {detail['action']} {what}")
        if "verification" not in stage:
            st.info("Verifying with fresh telemetry...")
    if "verification" in stage:
        event, detail = stage["verification"], stage["verification"]["details"]
        if detail["verified"]:
            st.success(f"**6. Verified healthy** · {_clock(event)} · service is up and serving requests again")
        else:
            st.error(f"**6. Not verified** · {_clock(event)} · {detail['status']}")


@st.fragment(run_every=3)
def _live() -> None:
    try:
        history = _history()
        latest = history.iloc[-1] if not history.empty else None
    except (requests.RequestException, ValueError, KeyError):
        st.error("Prometheus is not reachable. Check its port-forward.")
        return
    if latest is None or latest.sum() == 0:
        st.warning("No user traffic seen yet.")
    elif latest["Failed requests/s"] > 0.1 or latest["Successful requests/s"] < 0.1:
        st.error("### 🔴 SERVICE FAILING")
    else:
        st.success("### 🟢 SERVICE UP")
    if not history.empty:
        st.line_chart(history, color=["#d62728" if c.startswith("Failed") else "#2ca02c" for c in history.columns])
    _timeline()


def render() -> None:
    left, right = st.columns([3, 1])
    upload = left.file_uploader("Upload a new version of the application (.py)", type=["py"])
    if upload and left.button("Build and deploy", type="primary"):
        try:
            with st.spinner("Building the container image and deploying to Kubernetes..."):
                release.deploy_code(upload.getvalue().decode("utf-8"), upload.name)
        except Exception as exc:  # noqa: BLE001 — show any build or cluster failure to the presenter.
            left.error(str(exc))
    if right.button("Reset demo"):
        try:
            release.reset()
            right.success("Back to the original version")
        except Exception as exc:  # noqa: BLE001
            right.error(str(exc))
    st.markdown("**Or break the running service:**")
    for column, (name, title) in zip(st.columns(len(scenarios.SCENARIOS)), scenarios.SCENARIOS.items()):
        if column.button(title, key=f"fault-{name}", width="stretch"):
            try:
                with st.spinner(f"Injecting: {title}"):
                    scenarios.inject(name)
            except Exception as exc:  # noqa: BLE001
                st.error(str(exc))
    _live()
