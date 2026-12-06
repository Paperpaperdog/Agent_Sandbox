#!/usr/bin/env bash
# Configure credentials for the pinned SWE-perf Artifact Registry image.
#
# The upstream digest lives in a private Google Artifact Registry:
#   us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf6...
# Anonymous pulls return HTTP 401. Official SWE-perf docs expect you to
# authenticate with GCP and optionally copy images into your own project.
#
# Supported modes:
#   1) Interactive user login (gcloud auth login) — run on a machine with a browser
#      or use --no-browser and paste the verification code.
#   2) Service-account key via GOOGLE_APPLICATION_CREDENTIALS=/path/key.json
#      (key must have roles/artifactregistry.reader on gke-substrate-release
#       OR pull from a mirror you control after sweperf copy-images).
#   3) Mirror override: set SWEPERF_IMAGE_REF to your copied image@digest.
#
# This script never prints secret material.

set -o errexit
set -o nounset
set -o pipefail

REGISTRY_HOST=${REGISTRY_HOST:-us-docker.pkg.dev}
IMAGE_REF=${IMAGE_REF:-'us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea'}
GCLOUD_BIN=${GCLOUD_BIN:-}
ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
CACHE="$ROOT/.cache"
mkdir -p "$CACHE"

log() { printf '[auth] %s\n' "$*"; }
die() { printf '[auth] ERROR: %s\n' "$*" >&2; exit 1; }

find_gcloud() {
  if [[ -n "$GCLOUD_BIN" && -x "$GCLOUD_BIN" ]]; then
    printf '%s\n' "$GCLOUD_BIN"
    return
  fi
  if command -v gcloud >/dev/null 2>&1; then
    command -v gcloud
    return
  fi
  local candidate
  for candidate in \
    "$HOME/tools/google-cloud-sdk/bin/gcloud" \
    "$HOME/google-cloud-sdk/bin/gcloud" \
    /usr/bin/gcloud; do
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return
    fi
  done
  return 1
}

GCLOUD=$(find_gcloud) || die "gcloud not found. Install Google Cloud SDK, or set GCLOUD_BIN=/path/to/gcloud"

log "using gcloud: $GCLOUD"
"$GCLOUD" version 2>&1 | head -3 || true

# Prefer explicit service-account key if provided.
if [[ -n "${GOOGLE_APPLICATION_CREDENTIALS:-}" ]]; then
  [[ -f "$GOOGLE_APPLICATION_CREDENTIALS" ]] ||
    die "GOOGLE_APPLICATION_CREDENTIALS file missing: $GOOGLE_APPLICATION_CREDENTIALS"
  log "activating service account from GOOGLE_APPLICATION_CREDENTIALS (path only; secret not printed)"
  "$GCLOUD" auth activate-service-account --key-file="$GOOGLE_APPLICATION_CREDENTIALS" >/dev/null
else
  # Check whether any account is already logged in.
  ACCOUNTS=$("$GCLOUD" auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null || true)
  if [[ -z "$ACCOUNTS" ]]; then
    log "no active gcloud account; starting login"
    log "If this host has no browser, re-run with: $GCLOUD auth login --no-browser"
    if [[ "${1:-}" == "--no-browser" ]]; then
      "$GCLOUD" auth login --no-browser
    else
      "$GCLOUD" auth login --brief || {
        log "interactive login failed; try: $0 --no-browser"
        exit 2
      }
    fi
  else
    log "active account(s): $ACCOUNTS"
  fi
fi

# Configure Docker credential helper for Artifact Registry host.
if command -v docker >/dev/null 2>&1; then
  log "configuring docker credential helper for $REGISTRY_HOST"
  "$GCLOUD" auth configure-docker "$REGISTRY_HOST" --quiet
else
  log "docker not installed yet; writing helper instructions only"
  log "After installing Docker, run: $GCLOUD auth configure-docker $REGISTRY_HOST"
fi

# Probe registry with an access token (does not print the token).
log "probing registry read access for pinned digest..."
set +o errexit
TOKEN=$("$GCLOUD" auth print-access-token 2>"$CACHE/gcloud-token.err")
token_status=$?
set -o errexit
if [[ "$token_status" -ne 0 || -z "${TOKEN:-}" ]]; then
  die "could not obtain access token; see $CACHE/gcloud-token.err"
fi

HTTP=$(curl -sS -o "$CACHE/registry-probe.json" -w '%{http_code}' \
  -H "Authorization: Bearer ${TOKEN}" \
  "https://${REGISTRY_HOST}/v2/gke-substrate-release/benchmark/sweperf/manifests/sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea")
unset TOKEN

log "registry probe HTTP=$HTTP (body in $CACHE/registry-probe.json)"
case "$HTTP" in
  200)
    log "OK: credentials can read the pinned digest"
    printf '%s\n' "authorized" >"$CACHE/registry-auth-status.txt"
    ;;
  401|403)
    printf '%s\n' "denied" >"$CACHE/registry-auth-status.txt"
    cat >&2 <<EOF
[auth] BLOCKER: authenticated, but no permission on gke-substrate-release/benchmark.

Next options:
  1) Ask a project owner of gke-substrate-release to grant your account
     roles/artifactregistry.reader on repository "benchmark".
  2) On a GCP project you control, follow SWE-perf "Getting the Images":
       ./sweperf copy-images us-central1-docker.pkg.dev/<YOUR_PROJECT>/<REPO>
     then set IMAGE_REF / SWEPERF_IMAGE_REF to your mirror (same digest).
  3) As a last resort for exploration only, rebuild from gke-labs/sweperf
     generate-images (digest will NOT match the pinned Scenario A artifact).
EOF
    exit 3
    ;;
  *)
    printf '%s\n' "unexpected_$HTTP" >"$CACHE/registry-auth-status.txt"
    die "unexpected registry response HTTP=$HTTP"
    ;;
esac

if command -v docker >/dev/null 2>&1; then
  log "trying docker pull of pinned image..."
  docker pull "$IMAGE_REF"
  log "pull succeeded; run: bash $ROOT/inspect_artifact.sh"
else
  log "skip docker pull (no docker). Install Docker on a worker/VM, then:"
  log "  bash $ROOT/inspect_artifact.sh"
fi
