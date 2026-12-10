#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
install_dir="$repo_root/.tools/bin"
download_dir="$repo_root/.tools/downloads"
mkdir -p "$install_dir" "$download_dir"

case "$(uname -m)" in
  x86_64) architecture=amd64 ;;
  aarch64) architecture=arm64 ;;
  *) echo "Unsupported kubectl architecture: $(uname -m)" >&2; exit 1 ;;
esac

curl_args=(--fail --silent --show-error --location --connect-timeout 10 --max-time 120 --retry 4 --retry-all-errors --retry-delay 1)
version="$(curl "${curl_args[@]}" https://dl.k8s.io/release/stable.txt)"
base_url="https://dl.k8s.io/release/${version}/bin/linux/${architecture}"
curl "${curl_args[@]}" --continue-at - "$base_url/kubectl" -o "$download_dir/kubectl"
curl "${curl_args[@]}" "$base_url/kubectl.sha256" -o "$download_dir/kubectl.sha256"
printf '%s  %s\n' "$(cat "$download_dir/kubectl.sha256")" "$download_dir/kubectl" \
  | sha256sum --check --status || { echo "kubectl checksum verification failed" >&2; exit 1; }

install -m 0755 "$download_dir/kubectl" "$install_dir/kubectl"
echo "Installed kubectl ${version} to ${install_dir}/kubectl"
