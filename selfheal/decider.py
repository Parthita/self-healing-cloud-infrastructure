"""Second opinion from a decision model. It can hold back an action, never permit one."""
from __future__ import annotations

import requests

from .config import (
    DECIDER_MIN_PROBABILITY,
    DECIDER_MODEL,
    DECIDER_URL,
    LLM_API_KEY,
    LLM_TIMEOUT_SECONDS,
)
from .rca import RecoveryProposal


def review(incident: dict, proposal: RecoveryProposal) -> dict:
    """Ask whether the evidence justifies the action policy is about to allow."""
    body = {
        "model": DECIDER_MODEL,
        "state": {
            "metrics": incident.get("metrics", {}),
            "anomaly_reasons": incident.get("anomaly_reasons", []),
            "logs": (incident.get("logs") or [])[-10:],
            "recent_release": incident.get("recent_release"),
            "proposed_action": proposal.action,
            "proposed_cause": proposal.cause,
        },
        "questions": {
            "justified": {
                "type": "noul",
                "instructions": "Is the proposed Kubernetes recovery action justified by this incident evidence?",
                "criteria": {
                    "true": "The evidence shows a fault that this action is likely to fix",
                    "false": "The evidence is weak, unrelated, or this action would not fix the fault",
                },
            }
        },
    }
    result = {"model": DECIDER_MODEL, "probability": None, "minimum": DECIDER_MIN_PROBABILITY}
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
        probability = float(response.json()["answers"]["justified"]["noul"])
        if not 0 <= probability <= 1:
            raise ValueError("probability out of range")
    except (requests.RequestException, ValueError, KeyError, TypeError, RuntimeError) as exc:
        # Deterministic policy has already allowed the action and stays in charge.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return {**result, "status": "unavailable", "error": f"{type(exc).__name__} {status or ''}".strip()}
    verdict = "agrees" if probability >= DECIDER_MIN_PROBABILITY else "doubts"
    return {**result, "status": verdict, "probability": probability}


if __name__ == "__main__":
    # Connection check with a made-up incident; nothing is executed.
    sample = {"metrics": {"http_5xx_per_second": 1.2}, "logs": ["KeyError: 'INR'"],
              "recent_release": {"image": "selfheal-demo:rel-example"}}
    print(review(sample, RecoveryProposal(
        cause="Errors started after a release", evidence=["KeyError: 'INR'"], confidence=0.9,
        action="rollback", target="demo-app", rationale="example")))
