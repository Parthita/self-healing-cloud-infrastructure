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
    # Import into each node with ctr: kind's experimental Podman image loader
    # cannot inspect rootless Podman's localhost/ image references reliably.
    load_with_podman() {  # image name, Dockerfile
      local image="$1:0.1" file="$1-0.1.tar"
      local archive="${TMPDIR:-/tmp}/$file"
      podman build -t "$image" -f "$2" ./demo-app
      rm -f "$archive"
      podman save --format docker-archive --output "$archive" "localhost/$image"
      while IFS= read -r node; do
        [[ -n "$node" ]] || continue
        podman cp "$archive" "$node:/tmp/$file"
        podman exec "$node" ctr -n k8s.io images rm "localhost/$image" "docker.io/library/$image" || true
        podman exec "$node" ctr -n k8s.io images import "/tmp/$file"
        podman exec "$node" ctr -n k8s.io images tag --force "localhost/$image" "docker.io/library/$image"
      done < <(kind get nodes --name selfheal)
    }
    load_with_podman selfheal-demo ./demo-app/Dockerfile
    load_with_podman selfheal-store ./demo-app/Dockerfile.storefront
    ;;
  *) echo "CONTAINER_PROVIDER must be docker or podman (got: $provider)." >&2; exit 1 ;;
esac

