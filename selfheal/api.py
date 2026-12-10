"""Small local control API used by the Streamlit dashboard."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException

from .audit import record
from .collector import QUERIES, query_prometheus
from .config import AUDIT_PATH, DRY_RUN
from .loop import approve, get_pending, run_once

app = FastAPI(title="Self-Heal Control API", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok", "dry_run": DRY_RUN}


@app.get("/state")
def state():
    metrics = {}
    errors = {}
    for name, query in QUERIES.items():
        try:
            metrics[name] = query_prometheus(query)
        except Exception as exc:
            metrics[name] = None
            errors[name] = str(exc)
    return {"metrics": metrics, "errors": errors, "dry_run": DRY_RUN}


@app.get("/audit")
def audit(limit: int = 500):
    path = Path(AUDIT_PATH)
    if not path.exists():
        return {"events": []}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {"events": rows[-max(1, min(limit, 2000)): ]}


@app.get("/pending")
def pending():
    return {"incidents": get_pending()}


@app.post("/observe")
def observe():
    try:
        result = run_once()
        record("dashboard_observe", {"healthy": result.get("healthy")}, AUDIT_PATH)
        return result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/approve/{incident_id}")
def approve_incident(incident_id: str):
    try:
        return approve(incident_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

