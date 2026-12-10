import argparse
import pandas as pd
from .audit import record
from .rca import mock_diagnose
from .policy import PolicyEngine
from .executor import execute
from .verify import verify_recovery
from .config import AUDIT_PATH

def run_once(input_path: str):
    frame = pd.read_csv(input_path)
    latest = frame.iloc[-1]
    incident = {"metrics": {
        "pod_restarts": float(latest.get("pod_restarts") or 0),
        "memory_bytes": float(latest.get("memory_bytes") or 0),
        "cpu_cores": float(latest.get("cpu_cores") or 0),
        "http_5xx_per_second": float(latest.get("http_5xx_per_second") or 0),
    }}
    record("incident_observed", incident, AUDIT_PATH)
    proposal = mock_diagnose(incident)
    record("rca_proposal", proposal.model_dump(), AUDIT_PATH)
    engine = PolicyEngine()
    decision = engine.evaluate(proposal)
    record("policy_decision", decision.__dict__, AUDIT_PATH)
    if not decision.allowed:
        return {"proposal": proposal.model_dump(), "decision": decision.__dict__, "executed": False}
    result = execute(proposal.action, proposal.target)
    record("execution", result, AUDIT_PATH)
    engine.mark_executed(proposal.target)
    verification = verify_recovery()
    record("verification", verification, AUDIT_PATH)
    return {"proposal": proposal.model_dump(), "decision": decision.__dict__,
            "execution": result, "verification": verification}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/telemetry.csv")
    args = parser.parse_args()
    print(run_once(args.input))
