import importlib.util
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_store():
    path = Path(__file__).resolve().parents[1] / "demo-app" / "storefront.py"
    spec = importlib.util.spec_from_file_location("selfheal_storefront", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unreachable_backend_is_reported_and_counted_as_failed(monkeypatch):
    store = load_store()
    monkeypatch.setattr(store, "BACKEND", "http://127.0.0.1:9")
    before = store.REQUESTS.labels("failed")._value.get()
    assert store.products().status_code == 503
    assert store.REQUESTS.labels("failed")._value.get() == before + 1
