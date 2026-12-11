import logging
import time
from threading import Lock

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

app = FastAPI(title="SelfHeal Demo Service")
REQUESTS = Counter("demo_requests_total", "Total requests", ["route", "status"])
LATENCY = Histogram("demo_request_duration_seconds", "Request latency", ["route"])
ALLOCATED = Gauge("demo_debug_allocated_mb", "Current bounded debug allocation in MB")
_lock = Lock()
_retained: list[bytearray] = []
_leaked: list[bytearray] = []
MAX_LEAK_MB = 208
FAIL_AT_LEAK_MB = 168  # Beyond this there is too little memory to serve requests.
log = logging.getLogger("uvicorn.error")
_pool = {"exhausted": False}
PRICING: dict[str, float] = {}


def resident_allocation(mb: int) -> bytearray:
    """Touch each page so cgroup working-set telemetry sees the allocation."""
    block = bytearray(mb * 1024 * 1024)
    for offset in range(0, len(block), 4096):
        block[offset] = 1
    return block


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
async def health():
    return {"status": "ok"}


@app.get("/work")
def work(iterations: int = Query(default=100_000, ge=1, le=5_000_000)):
    if sum(len(item) for item in _leaked) >= FAIL_AT_LEAK_MB * 1024 * 1024:
        log.error("memory exhausted: cannot allocate a request buffer")
        raise HTTPException(status_code=500, detail="out of memory")
    if _pool["exhausted"]:
        log.error("database connection pool exhausted: 20/20 connections in use, none released")
        raise HTTPException(status_code=500, detail="no database connection available")
    value = 0
    for i in range(iterations):
        value = (value * 31 + i) % 1_000_003
    # New in this release: price the result. The config entry was never added.
    price = value * PRICING["INR"]
    return {"result": value, "price": price}


@app.get("/debug/allocate")
def allocate(mb: int = Query(default=16, ge=1, le=128),
             seconds: int = Query(default=10, ge=1, le=30)):
    # Bounded, local-demo-only memory pressure. Allocation is released after sleep.
    block = resident_allocation(mb)
    with _lock:
        total_mb = sum(len(item) for item in _leaked) / (1024 * 1024)
    ALLOCATED.set(total_mb + mb)
    time.sleep(seconds)
    del block
    ALLOCATED.set(total_mb)
    return {"allocated_mb": mb, "duration_seconds": seconds}


@app.get("/debug/leak")
def leak(mb: int = Query(default=24, ge=1, le=32)):
    """Bounded local-demo memory leak; a rollout restart releases retained pages."""
    with _lock:
        allocated_mb = sum(len(item) for item in _leaked) // (1024 * 1024)
        if allocated_mb + mb > MAX_LEAK_MB:
            raise HTTPException(status_code=429, detail="bounded leak capacity reached")
        # Check the cap before touching pages, so a rejected allocation cannot
        # transiently exceed the container memory limit.
        block = resident_allocation(mb)
        _leaked.append(block)
        allocated_mb += mb
    ALLOCATED.set(allocated_mb)
    return {"retained_mb": allocated_mb, "limit_mb": MAX_LEAK_MB}


@app.get("/debug/fail")
def fail(enabled: bool = True):
    if enabled:
        raise HTTPException(status_code=500, detail="controlled demo failure")
    return {"status": "disabled"}


@app.get("/debug/exhaust-pool")
def exhaust_pool():
    """Simulated stuck connections; a process restart releases them."""
    _pool["exhausted"] = True
    log.warning("database connections are not being returned to the pool")
    return {"pool": "exhausted"}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)
