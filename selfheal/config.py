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
MEMORY_LIMIT_BYTES = int(os.getenv("MEMORY_LIMIT_BYTES", str(256 * 1024 * 1024)))
CPU_LIMIT_CORES = float(os.getenv("CPU_LIMIT_CORES", "0.5"))
AUDIT_PATH = os.getenv("AUDIT_PATH", "data/audit.jsonl")
GROUND_TRUTH_PATH = os.getenv("GROUND_TRUTH_PATH", "data/ground_truth.jsonl")
