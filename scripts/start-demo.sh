#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

KUBE_CONTEXT="${KUBE_CONTEXT:-kind-selfheal}"
PYTHON="${PYTHON:-uv run python}"

kubectl --context "$KUBE_CONTEXT" rollout status deployment/demo-app --timeout=180s
kubectl --context "$KUBE_CONTEXT" rollout status deployment/storefront --timeout=180s
kubectl --context "$KUBE_CONTEXT" rollout status deployment/loadgen --timeout=180s
kubectl --context "$KUBE_CONTEXT" -n monitoring wait --for=condition=Ready pods --all --timeout=300s

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

kubectl --context "$KUBE_CONTEXT" -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 >/dev/null 2>&1 &
PIDS+=($!)

kubectl --context "$KUBE_CONTEXT" port-forward svc/storefront 8081:8000 >/dev/null 2>&1 &
PIDS+=($!)

$PYTHON -m uvicorn selfheal.api:app --host 127.0.0.1 --port 8080 &
PIDS+=($!)

$PYTHON -m selfheal.loop --interval 5 &
PIDS+=($!)

echo ""
echo "=== Self-Healing Cloud Infrastructure Ready ==="
echo "Operations Console : http://127.0.0.1:8080"
echo "Swagger UI         : http://127.0.0.1:8080/docs"
echo "ReDoc              : http://127.0.0.1:8080/redoc"
echo "Campus Store       : http://127.0.0.1:8081"
echo "Prometheus         : http://127.0.0.1:9090"
echo "Press Ctrl+C to stop all services."

wait
