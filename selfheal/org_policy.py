"""The organisation's own policy gate: it can tighten the built-in limits, never loosen them."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PATH = "data/org_policy.json"
Mode = Literal["automatic", "approval", "blocked"]


class ActionModes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restart: Mode = "automatic"
    scale: Mode = "automatic"
    rollback: Mode = "automatic"


class OrgPolicy(BaseModel):
    """Bounds here are the hard limits, so a stored file cannot weaken them."""

    model_config = ConfigDict(extra="forbid")

    actions: ActionModes = Field(default_factory=ActionModes)
    min_confidence: float = Field(default=0.75, ge=0.75, le=1)
    max_replicas: int = Field(default=4, ge=1, le=4)
    cooldown_seconds: int = Field(default=120, ge=120, le=3600)
    second_opinion_min: float = Field(default=0.5, ge=0.5, le=0.95)
    when_second_opinion_missing: Literal["proceed", "approval"] = "proceed"


def policy_path() -> Path:
    return Path(os.getenv("ORG_POLICY_PATH", DEFAULT_PATH))


def load(path: Path | None = None) -> OrgPolicy:
    """Raise ValueError for an unreadable policy so that callers can fail closed."""
    path = path or policy_path()
    if not path.exists():
        return OrgPolicy()
    return OrgPolicy.model_validate_json(path.read_text(encoding="utf-8"))


def save(policy: OrgPolicy, path: Path | None = None) -> None:
    path = path or policy_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(policy.model_dump(), indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
