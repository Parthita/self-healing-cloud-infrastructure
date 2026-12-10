import time
from threading import Lock

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

app = FastAPI(title="SelfHeal Demo Service")
REQUESTS = Counter("demo_requests_total", "Total requests", ["route", "status"])
LATENCY = Histogram("demo_request_duration_seconds", "Request latency", ["route"])
ALLOCATED = Gauge("demo_debug_allocated_mb", "Current bounded debug allocation in MB")
_lock = Lock()
_retained: list[bytearray] = []


@app.middleware("http")
async def observe_requests(request, call_next):
    route = request.url.path
    start = time.perf_counter()
    try:
        response = await call_next(request)
        REQUESTS.labels(route, str(response.status_code)).inc()
        return response
    except Exception:
        REQUESTS.labels(route, "500").inc()
        raise
    finally:
        LATENCY.labels(route).observe(time.perf_counter() - start)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/work")
def work(iterations: int = Query(default=100_000, ge=1, le=5_000_000)):
    value = 0
    for i in range(iterations):
        value = (value * 31 + i) % 1_000_003
    return {"result": value}


@app.get("/debug/allocate")
def allocate(mb: int = Query(default=16, ge=1, le=128),
             seconds: int = Query(default=10, ge=1, le=30)):
    # Bounded, local-demo-only memory pressure. Allocation is released after sleep.
    block = bytearray(mb * 1024 * 1024)
    ALLOCATED.set(mb)
    time.sleep(seconds)
    del block
    ALLOCATED.set(0)
    return {"allocated_mb": mb, "duration_seconds": seconds}


@app.get("/debug/fail")
def fail(enabled: bool = True):
    if enabled:
        raise HTTPException(status_code=500, detail="controlled demo failure")
    return {"status": "disabled"}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)
