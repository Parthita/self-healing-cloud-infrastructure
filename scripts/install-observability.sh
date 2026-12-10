#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -d "$repo_root/.tools/bin" ]]; then
  export PATH="$repo_root/.tools/bin:$PATH"
fi
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
helm upgrade --install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring --set grafana.enabled=false \
  --set alertmanager.enabled=false --set nodeExporter.enabled=false \
  --set prometheus.prometheusSpec.scrapeInterval=5s
