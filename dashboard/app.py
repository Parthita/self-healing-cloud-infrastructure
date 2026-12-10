import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
from live_demo import render as render_live_demo

API = os.getenv("SELFHEAL_API_URL", "http://127.0.0.1:8080").rstrip("/")
st.set_page_config(page_title="Self-Healing Cloud", page_icon="🛠️", layout="wide")
st.title("Self-Healing Cloud Infrastructure")
st.caption("Observe → Detect → Diagnose → Govern → Recover → Verify")

try:
    state = requests.get(f"{API}/state", timeout=3).json()
    pending = requests.get(f"{API}/pending", timeout=3).json().get("incidents", {})
    events = requests.get(f"{API}/audit", timeout=3).json().get("events", [])
except requests.RequestException as exc:
    st.error(f"Control API unavailable at {API}: {exc}")
    st.code("python -m uvicorn selfheal.api:app --host 127.0.0.1 --port 8080")
    st.stop()

metrics = state.get("metrics", {})
cols = st.columns(4)
cols[0].metric("Control plane", "Connected")
cols[1].metric("Execution mode", "DRY RUN" if state.get("dry_run") else "LIVE")
cols[2].metric("Pending approvals", str(len(pending)))
cols[3].metric("Audit events", str(len(events)))

with st.expander("What these signals mean", expanded=False):
    st.write("The monitor reads live Prometheus data for the demo service. A diagnosis includes its measured evidence. Policy blocks unknown targets and unsafe actions, applies a cooldown, and requires a person to approve low confidence actions. Verification checks new telemetry after an approved live action.")
    if state.get("errors"):
        st.warning("Some metrics are not available yet. Check Prometheus target status and let the first scrape complete.")

tab_demo, tab_health, tab_incidents, tab_research = st.tabs(["Live demo", "Infrastructure health", "Incidents and approvals", "Experiments"])
with tab_demo:
    render_live_demo()

with tab_health:
    mcols = st.columns(3)
    for col, label, key, fmt in [
        (mcols[0], "CPU cores", "cpu_cores", ".3f"),
        (mcols[1], "Memory (MiB)", "memory_bytes", ".1f"),
        (mcols[2], "HTTP 5xx / sec", "http_5xx_per_second", ".3f"),
        (mcols[0], "Pod restarts", "pod_restarts", ".0f"),
        (mcols[1], "Requests / sec", "http_requests_per_second", ".2f"),
        (mcols[2], "p95 latency (sec)", "request_latency_p95_seconds", ".3f"),
    ]:
        value = metrics.get(key)
        if key == "memory_bytes" and value is not None:
            value = value / (1024 * 1024)
        col.metric(label, "Unavailable" if value is None else format(value, fmt))
    if st.button("Run observation now", type="primary"):
        response = requests.post(f"{API}/observe", timeout=200)
        if response.ok:
            st.json(response.json())
            st.rerun()
        st.error(response.text)
    if metrics:
        st.dataframe(pd.DataFrame([metrics]), use_container_width=True)

with tab_incidents:
    if pending:
        for incident_id, incident in pending.items():
            proposal = incident["proposal"]
            with st.expander(f"Approval required · {proposal['action']} · {incident_id}", expanded=True):
                st.write(proposal.get("cause"))
                st.write(proposal.get("rationale"))
                st.write("Evidence", proposal.get("evidence"))
                st.warning("Clicking approve requests the configured action. With DRY_RUN=true, it records a simulated request without changing Kubernetes.")
                if st.button("Approve this action", key=f"approve-{incident_id}"):
                    response = requests.post(f"{API}/approve/{incident_id}", timeout=200)
                    if response.ok:
                        st.success("Approval recorded")
                        st.json(response.json())
                        st.rerun()
                    st.error(response.text)
    else:
        st.info("There are no pending approvals.")
    if events:
        df = pd.DataFrame(events)
        st.subheader("Incident and recovery history")
        st.dataframe(df, use_container_width=True, hide_index=True)

with tab_research:
    report = Path("reports/evaluation.json")
    if report.exists():
        result = json.loads(report.read_text(encoding="utf-8"))
        st.subheader("Measured benchmark results")
        st.caption(f"Input: {result.get('input')} · rows: {result.get('rows')} · independent experiment groups: {result.get('experiments')}")
        st.json(result.get("anomaly_detection", {}))
        st.json(result.get("failure_prediction", {}))
        st.write("Split", result.get("split"))
    else:
        st.info("No experiment report exists yet. Run the documented leakage-aware evaluation after preparing labeled data.")
