"""Small local control API used by the Streamlit dashboard."""
from __future__ import annotations

import json
from pathlib import Path

import requests
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from .audit import record
from .collector import QUERIES, query_prometheus
from .config import AUDIT_PATH, DRY_RUN, LLM_API_KEY, LLM_ENABLED, LLM_MODEL
from .console import admin, router
from .loop import POLICY, approve, get_pending, run_once
from .rca import diagnose

app = FastAPI(title="Self-Heal Control API", version="1.0.0")
# Refuse other host names, so a web page cannot reach this local API by DNS rebinding.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.include_router(router)


@app.get("/health")
def health():
    return {"status": "ok", "dry_run": DRY_RUN, "llm_enabled": LLM_ENABLED, "llm_configured": bool(LLM_API_KEY), "llm_model": LLM_MODEL}


@app.post("/demo/diagnose")
def demo_diagnose():
    """Run an evidence packet through RCA and policy without requiring a cluster."""
    incident = {
        "incident_id": "demo-memory-pressure",
        "observed_at": "synthetic-demo-packet",
        "metrics": {"cpu_cores": 0.18, "memory_bytes": 251658240, "pod_restarts": 0,
                    "http_requests_per_second": 2.4, "http_5xx_per_second": 0.0,
                    "request_latency_p95_seconds": 0.08},
        "memory_limit_bytes": 268435456,
        "cpu_limit_cores": 0.5,
        "failure_probability": None,
        "anomaly_reasons": ["memory usage is 93.75% of the 256 MiB container limit"],
        "logs": ["demo-app: simulated allocation growth; request path remains healthy"],
    }
    proposal = diagnose(incident)
    decision = POLICY.evaluate(proposal)
    record("demo_diagnosis", {"incident": incident, "proposal": proposal.model_dump(), "policy": decision.__dict__}, AUDIT_PATH)
    return {"incident": incident, "proposal": proposal.model_dump(), "policy": decision.__dict__, "execution": "not requested by demo endpoint"}


@app.get("/state")
def state():
    metrics = {}
    errors = {}
    for name, query in QUERIES.items():
        try:
            metrics[name] = query_prometheus(query)
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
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


@app.post("/approve/{incident_id}", dependencies=[Depends(admin)])
def approve_incident(incident_id: str):
    try:
        return approve(incident_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

