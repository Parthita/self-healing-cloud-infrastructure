import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

def record(event_type: str, details: dict[str, Any], path: str = "data/audit.jsonl") -> dict:
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "details": details,
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, sort_keys=True) + "\n")
    return event
