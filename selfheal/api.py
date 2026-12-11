"""Small local control API behind the web console."""
from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from .audit import record
from .config import AUDIT_PATH, DRY_RUN, LLM_API_KEY, LLM_ENABLED, LLM_MODEL
from .console import admin, from_dashboard, router
from .loop import POLICY, approve
from .rca import diagnose

TAGS = [
    {"name": "System", "description": "API readiness and cluster-free diagnostic demo."},
    {"name": "Console", "description": "Live cluster overview and audit history."},
    {"name": "Demo Controls", "description": "Release deployment, fault injection, and environment reset."},
    {"name": "Policy", "description": "Organisation recovery policy and operator approvals."},
]

app = FastAPI(
    title="Self-Heal Control API",
    version="1.0.0",
    description=(
        "Policy-governed Kubernetes self-healing control plane. "
        "Swagger UI is available at `/docs` and ReDoc at `/redoc`."
    ),
    openapi_tags=TAGS,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)
# Refuse other host names, so a web page cannot reach this local API by DNS rebinding.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.include_router(router)


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "dry_run": DRY_RUN, "llm_enabled": LLM_ENABLED, "llm_configured": bool(LLM_API_KEY), "llm_model": LLM_MODEL}


@app.post("/demo/diagnose", dependencies=[Depends(from_dashboard)], tags=["System"])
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
        "anomaly_reasons": ["memory usage is 93.75% of the 256 MiB container limit"],
        "logs": ["demo-app: simulated allocation growth; request path remains healthy"],
    }
    proposal = diagnose(incident)
    decision = POLICY.evaluate(proposal)
    record("demo_diagnosis", {"incident": incident, "proposal": proposal.model_dump(), "policy": decision.__dict__}, AUDIT_PATH)
    return {"incident": incident, "proposal": proposal.model_dump(), "policy": decision.__dict__, "execution": "not requested by demo endpoint"}


@app.post("/approve/{incident_id}", dependencies=[Depends(admin)], tags=["Policy"])
def approve_incident(incident_id: str):
    try:
        return approve(incident_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

