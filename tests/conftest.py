import os

# Tests must never call a paid or rate-limited model, whatever the local .env says.
# load_dotenv does not override variables that are already set.
os.environ["LLM_ENABLED"] = "false"
os.environ["DECIDER_ENABLED"] = "false"
