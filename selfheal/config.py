import os

from dotenv import load_dotenv

load_dotenv()

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")
PROMETHEUS_TIMEOUT = float(os.getenv("PROMETHEUS_TIMEOUT_SECONDS", "5"))
KUBE_CONTEXT = os.getenv("KUBE_CONTEXT", "kind-selfheal")
NAMESPACE = os.getenv("NAMESPACE", "default")
TARGET_DEPLOYMENT = os.getenv("TARGET_DEPLOYMENT", "demo-app")
DRY_RUN = os.getenv("DRY_RUN", "true").lower() != "false"
MIN_CONFIDENCE = max(0.75, float(os.getenv("MIN_CONFIDENCE", "0.75")))
MAX_REPLICAS = min(4, max(1, int(os.getenv("MAX_REPLICAS", "4"))))
COOLDOWN_SECONDS = max(120, int(os.getenv("COOLDOWN_SECONDS", "120")))
MAX_ACTIONS_PER_HOUR = min(10, max(1, int(os.getenv("MAX_ACTIONS_PER_HOUR", "4"))))
CIRCUIT_BREAKER_THRESHOLD = min(5, max(2, int(os.getenv("CIRCUIT_BREAKER_THRESHOLD", "2"))))
SCALE_DOWN_COOLDOWN_SECONDS = 300  # Removing capacity waits longer than adding it.
MEMORY_LIMIT_BYTES = int(os.getenv("MEMORY_LIMIT_BYTES", str(256 * 1024 * 1024)))
MEMORY_ALERT_RATIO = min(0.9, max(0.75, float(os.getenv("MEMORY_ALERT_RATIO", "0.85"))))
CPU_LIMIT_CORES = float(os.getenv("CPU_LIMIT_CORES", "0.5"))
POLICY_ADMIN_TOKEN = os.getenv("POLICY_ADMIN_TOKEN", "").strip()
# A Google Chat space webhook. It contains a secret, so keep it only in .env.
GCHAT_WEBHOOK_URL = os.getenv("GCHAT_WEBHOOK_URL", "").strip()
MONITOR_MODES = ("selfheal", "reactive")
MONITOR_MODE = os.getenv("MONITOR_MODE", "selfheal").strip().lower()
if MONITOR_MODE not in MONITOR_MODES:
    raise ValueError(f"MONITOR_MODE must be one of {MONITOR_MODES}, got {MONITOR_MODE!r}")
AUDIT_PATH = os.getenv("AUDIT_PATH", "data/audit.jsonl")
GROUND_TRUTH_PATH = os.getenv("GROUND_TRUTH_PATH", "data/ground_truth.jsonl")
LLM_ENABLED = os.getenv("LLM_ENABLED", "false").lower() == "true"
LLM_API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL", "meta/muse-ember-1.1:free")
# Muse Ember always reasons; a low effort keeps the answer quick.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "low")
DECIDER_ENABLED = os.getenv("DECIDER_ENABLED", "false").lower() == "true"
DECIDER_MODEL = os.getenv("DECIDER_MODEL", "perplexity/pplx-decider-v1.3:free")
DECIDER_URL = os.getenv("DECIDER_URL", "https://openrouter.ai/api/alpha/decisions")
DECIDER_MIN_PROBABILITY = min(0.95, max(0.5, float(os.getenv("DECIDER_MIN_PROBABILITY", "0.5"))))
LLM_TIMEOUT_SECONDS = max(2.0, float(os.getenv("LLM_TIMEOUT_SECONDS", "60")))
