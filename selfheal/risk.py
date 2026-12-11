"""Ask the decision model how likely a failure is, while requests still succeed.

The answer is advice for the operator: it is not an incident, never changes a
policy decision and never triggers an action. It is asked in the background and
only when the model, the logs or the memory trend have already raised a flag.
"""
from __future__ import annotations

import threading
import time

import requests

from .audit import record
from .config import (
    AUDIT_PATH,
    DECIDER_ENABLED,
    DECIDER_MODEL,
    DECIDER_URL,
    LLM_API_KEY,
    LLM_TIMEOUT_SECONDS,
)

HORIZON_SECONDS = 120
REPEAT_SECONDS = 60  # Free model routes are rate limited.
_asked = {"at": float("-inf")}


def estimate(state: dict) -> dict:
    """The probability that user requests will be failing within the horizon."""
    body = {
        "model": DECIDER_MODEL,
        "state": state,
        "questions": {
            "will_fail": {
                "type": "noul",
                "instructions": "Requests are succeeding now. If nothing is done, will this service be failing "
                                "user requests within the next two minutes? The memory limit is 256 MiB.",
                "criteria": {
                    "true": "The evidence shows a developing fault that is likely to make requests fail soon",
                    "false": "Requests are likely to keep succeeding for the next two minutes",
                },
            }
        },
    }
    result = {"model": DECIDER_MODEL, "horizon_seconds": HORIZON_SECONDS, "probability": None}
    try:
        if not LLM_API_KEY:
            raise RuntimeError("no API key")
        response = requests.post(
            DECIDER_URL,
            headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"},
            json=body,
            timeout=LLM_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        probability = float(response.json()["answers"]["will_fail"]["noul"])
        if not 0 <= probability <= 1:
            raise ValueError("probability out of range")
    except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return {**result, "status": "unavailable", "error": f"{type(exc).__name__} {status or ''}".strip()}
    return {**result, "status": "estimated", "probability": probability}


def _ask(state: dict) -> None:
    record("risk_estimate", {**estimate(state), "signals": state["signals"]}, AUDIT_PATH)


def request(metrics: dict, logs: list[str], trend: dict | None, model: dict | None) -> bool:
    """Start an estimate if something is flagged and nothing is failing yet."""
    failing = metrics.get("http_5xx_per_second", 0) >= 0.1 or metrics.get("replicas_available") == 0
    flagged_logs = [line for line in logs if any(word in line for word in ("ERROR", "WARNING", "Error"))]
    signals = [name for name, present in (
        ("abnormal metrics", bool(model and model["abnormal"])),
        ("log warnings", bool(flagged_logs)),
        ("memory trend", bool(trend)),
    ) if present]
    if not DECIDER_ENABLED or failing or not signals or time.monotonic() - _asked["at"] < REPEAT_SECONDS:
        return False
    _asked["at"] = time.monotonic()
    state = {"metrics": metrics, "logs": logs[-10:], "memory_trend": trend,
             "abnormality_score": model["score"] if model else None, "signals": signals}
    threading.Thread(target=_ask, args=(state,), daemon=True).start()
    return True
