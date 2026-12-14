#!/bin/bash
# Run 01-deploy.sh and ALWAYS write the exit code to DEPLOY_EXIT_FILE.
# Avoids set -e swallowing the status before the caller can record it
# (regression: OAR 4382249 — prepare failed, deploy.exit never written).
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]:-$0}")"

EXIT_FILE=${DEPLOY_EXIT_FILE:?DEPLOY_EXIT_FILE required}
LOG_FILE=${DEPLOY_LOG_FILE:-}

set +e
if [[ -n "$LOG_FILE" ]]; then
  ./01-deploy.sh >>"$LOG_FILE" 2>&1
  rc=$?
else
  ./01-deploy.sh
  rc=$?
fi
set -e

printf '%s\n' "$rc" | tee "$EXIT_FILE" >/dev/null
printf '%s\n' "$rc" >"$EXIT_FILE"
exit "$rc"
