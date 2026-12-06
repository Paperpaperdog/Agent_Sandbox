#!/usr/bin/env bash
# Copy these automation scripts into an Agent Substrate checkout.
# Run from the frontend or control-plane host after cloning substrate.
#
# Usage:
#   sync-to-substrate.sh [--dry-run] [<checkout>|/path/to/checkout/deploy/substrate]
#
# Destination must resolve to <verified-checkout>/deploy/substrate.
# Passing SUBSTRATE_REPO_ROOT (checkout root) is accepted and rewritten safely.

set -o errexit
set -o nounset
set -o pipefail

deploy_dir=$(cd -- "$(dirname -- "$0")" && pwd)
# shellcheck source=tools/path-safety.sh
source "$deploy_dir/tools/path-safety.sh"

dry_run=false
if [[ "${1:-}" == "--dry-run" ]]; then
  dry_run=true
  shift
fi

raw=${1:-${SUBSTRATE_REPO_ROOT:-/root/sandbox-platforms/substrate}}
dest=$(normalize_sync_destination "$raw") || exit 1
checkout=$(dirname -- "$(dirname -- "$dest")")

printf 'Source:      %s/\n' "$deploy_dir"
printf 'Checkout:    %s\n' "$checkout"
printf 'Destination: %s/\n' "$dest"

if [[ "$dry_run" == true ]]; then
  printf 'Dry run only; no files copied.\n'
  rsync -a --delete --dry-run \
    --exclude '.logs/' \
    --exclude '.state/' \
    --exclude 'config.env' \
    "$deploy_dir/" "$dest/"
  exit 0
fi

mkdir -p "$dest"
rsync -a --delete \
  --exclude '.logs/' \
  --exclude '.state/' \
  --exclude 'config.env' \
  "$deploy_dir/" "$dest/"

printf 'Synced deploy/substrate -> %s\n' "$dest"
printf 'Next:\n'
printf '  cp %s/config.env.example %s/config.env\n' "$dest" "$dest"
printf '  # edit hosts / REGISTRY_ENDPOINT / SUBSTRATE_REPO_ROOT\n'
printf '  sudo %s/deploy-all.sh\n' "$dest"
