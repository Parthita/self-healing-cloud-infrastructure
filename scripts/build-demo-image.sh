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
    echo "Install Docker or Podman before building the demo image." >&2
    exit 1
  fi
fi

export KIND_EXPERIMENTAL_PROVIDER="$provider"

case "$provider" in
  docker)
    docker build -t selfheal-demo:0.1 ./demo-app
    kind load docker-image selfheal-demo:0.1 --name selfheal
    docker build -t selfheal-store:0.1 -f ./demo-app/Dockerfile.storefront ./demo-app
    kind load docker-image selfheal-store:0.1 --name selfheal
    ;;
  podman)
    podman build -t selfheal-demo:0.1 ./demo-app
    # Import into each node with ctr: kind's experimental Podman image loader
    # cannot inspect rootless Podman's localhost/ image references reliably.
    archive="${TMPDIR:-/tmp}/selfheal-demo-0.1.tar"
    rm -f "$archive"
    podman save --format docker-archive --output "$archive" localhost/selfheal-demo:0.1
    while IFS= read -r node; do
      [[ -n "$node" ]] || continue
      podman cp "$archive" "$node:/tmp/selfheal-demo-0.1.tar"
      podman exec "$node" ctr -n k8s.io images rm localhost/selfheal-demo:0.1 docker.io/library/selfheal-demo:0.1 || true
      podman exec "$node" ctr -n k8s.io images import /tmp/selfheal-demo-0.1.tar
      podman exec "$node" ctr -n k8s.io images tag --force localhost/selfheal-demo:0.1 docker.io/library/selfheal-demo:0.1
    done < <(kind get nodes --name selfheal)
    ;;
  *) echo "CONTAINER_PROVIDER must be docker or podman (got: $provider)." >&2; exit 1 ;;
esac

