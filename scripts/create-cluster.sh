#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -d "$repo_root/.tools/bin" ]]; then
  export PATH="$repo_root/.tools/bin:$PATH"
fi

provider="${CONTAINER_PROVIDER:-}"
if [[ -z "$provider" ]]; then
  if command -v docker >/dev/null 2>&1; then
    provider=docker
  elif command -v podman >/dev/null 2>&1; then
    provider=podman
  else
    echo "Install Docker or Podman before creating the local kind cluster." >&2
    exit 1
  fi
fi

case "$provider" in
  docker) command -v docker >/dev/null || { echo "CONTAINER_PROVIDER=docker but docker is unavailable." >&2; exit 1; } ;;
  podman) command -v podman >/dev/null || { echo "CONTAINER_PROVIDER=podman but podman is unavailable." >&2; exit 1; } ;;
  *) echo "CONTAINER_PROVIDER must be docker or podman (got: $provider)." >&2; exit 1 ;;
esac

export KIND_EXPERIMENTAL_PROVIDER="$provider"
kind create cluster --name selfheal --config deploy/kind-config.yaml
kubectl cluster-info --context kind-selfheal
