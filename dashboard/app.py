import json
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Self-Healing Cloud", layout="wide")
st.title("Self-Healing Cloud Infrastructure")
path = Path("data/audit.jsonl")
if not path.exists():
    st.info("No audit events yet. Run the pipeline to populate data/audit.jsonl.")
else:
    events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    frame = pd.DataFrame(events)
    st.metric("Recorded decisions/events", len(frame))
    st.dataframe(frame, use_container_width=True)
