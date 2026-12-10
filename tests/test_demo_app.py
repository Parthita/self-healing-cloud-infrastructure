import asyncio
import importlib.util
from functools import lru_cache
from pathlib import Path

import pytest
from fastapi import HTTPException


@lru_cache(maxsize=1)
def load_demo():
    path = Path(__file__).resolve().parents[1] / "demo-app" / "app.py"
    spec = importlib.util.spec_from_file_location("selfheal_demo_service", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_health_and_bounded_memory_fault():
    module = load_demo()
    assert asyncio.run(module.health()) == {"status": "ok"}
    response = module.leak(mb=1)
    assert response["retained_mb"] <= module.MAX_LEAK_MB


def test_demo_failure_endpoint_is_a_controlled_5xx():
    with pytest.raises(HTTPException) as exc:
        load_demo().fail()
    assert exc.value.status_code == 500

