import os

# Tests must never call a paid or rate-limited model, whatever the local .env says.
# load_dotenv does not override variables that are already set.
os.environ["LLM_ENABLED"] = "false"
os.environ["DECIDER_ENABLED"] = "false"
os.environ["ORG_POLICY_PATH"] = "data/test-org-policy-never-written.json"
os.environ["POLICY_ADMIN_TOKEN"] = "test-admin-token"
os.environ["GCHAT_WEBHOOK_URL"] = ""  # Tests must never post to a real space.

import pytest


@pytest.fixture(autouse=True)
def no_live_model(monkeypatch):
    """Tests must not read a running Prometheus; those about the model replace this."""
    from selfheal import loop

    monkeypatch.setattr(loop, "live_assessment", lambda: None)
