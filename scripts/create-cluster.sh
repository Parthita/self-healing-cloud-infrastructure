#!/usr/bin/env bash
set -euo pipefail
kind create cluster --name selfheal --config deploy/kind-config.yaml
kubectl cluster-info --context kind-selfheal
