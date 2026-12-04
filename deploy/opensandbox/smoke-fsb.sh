#!/usr/bin/env bash
# Template build + create_from_template + exec + destroy smoke test.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"
ensure_kubeconfig
require_cmd python3

DP="${DATAPLANE_NS}"
API_KEY="$(api_key_from_cm)"
VENV="${FSB_SMOKE_VENV:-/root/venv-osb}"

if [[ ! -d "$VENV" ]]; then
  log "Creating venv $VENV"
  python3 -m venv "$VENV"
  # shellcheck disable=SC1090
  source "$VENV/bin/activate"
  pip install -q -U pip
  pip install -q opensandbox
else
  # shellcheck disable=SC1090
  source "$VENV/bin/activate"
fi

pkill -f "port-forward svc/opensandbox-server" 2>/dev/null || true
sleep 1
kubectl -n "${SYSTEM_NS}" port-forward svc/opensandbox-server 8080:80 >/tmp/pf-osb-smoke.log 2>&1 &
echo $! >/tmp/pf-osb-smoke.pid
trap 'kill "$(cat /tmp/pf-osb-smoke.pid)" 2>/dev/null || true' EXIT
sleep 3

# Prefer curl for template create (more reliable over flaky port-forwards), then SDK for sandbox.
log "POST /v1/templates"
RESP="$(curl -fsS -H "Content-Type: application/json" -H "OPEN-SANDBOX-API-KEY: ${API_KEY}" \
  -d "{\"image\":\"${GOLDEN_IMAGE}\",\"publish\":\"s3://${S3_BUCKET}/publish\",\"format\":\"native\"}" \
  http://127.0.0.1:8080/v1/templates)"
echo "$RESP"
TID="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["templateId"])' "$RESP")"
echo "$TID" >/root/fsb-template-id.txt

for i in $(seq 1 90); do
  PHASE="$(kubectl get sandboxtemplate "$TID" -n "$DP" -o jsonpath='{.status.phase}' 2>/dev/null || echo missing)"
  log "template ${TID} phase=${PHASE} (${i}/90)"
  case "$PHASE" in
    Succeeded) break ;;
    Failed|Error) kubectl get sandboxtemplate "$TID" -n "$DP" -o yaml | tail -40; die "template failed" ;;
  esac
  sleep 5
done
[[ "${PHASE:-}" == "Succeeded" ]] || die "template did not Succeed"

python3 "${ROOT_DIR}/opensandbox/examples/smoke_fsb.py" \
  --api-key "$API_KEY" \
  --template-id "$TID" \
  --skip-create-template \
  --image "$GOLDEN_IMAGE" \
  --publish "s3://${S3_BUCKET}/publish"

kubectl get sandboxtemplates -n "$DP" -o wide || true
kubectl get sandboxes.sandbox.fast.io -A -o wide || true
log "SMOKE_OK template=$TID"
