#!/usr/bin/env bash
set -euo pipefail
EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=ea1e753b5021f8848390e56bbdbeb56449c26f88
KEY=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day/.ephemeral_ssh/id_ed25519_reservation
JOB_ID=4385937
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
LOG="$EVID/orchestrate.log"
say(){ echo "$(date -Is) $*" | tee -a "$LOG"; }
fail(){
  say "FAIL: $*"
  { echo "status=FAILED"; echo "error=$*"; echo "at=$(date -Is)"; echo "git_sha=$GIT_SHA"; echo "preserve=$PRESERVE"; echo "job=$JOB_ID"; echo "phase=batch_retry"; } > "$EVID/CAMPAIGN_STATUS.txt"
  exit 1
}
ssh_opts=(-i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SSH=(ssh "${ssh_opts[@]}")
RSYNC_SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
CP=10.158.28.1

say "phase=batch_retry_start git_sha=$GIT_SHA"

# Preflight key non-empty + capacity
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/batch_retry_preflight.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:$PATH
export PYTHONPATH=/root/Agent_Sandbox
python3 - <<'PY'
from pathlib import Path
vals={}
for ln in Path("/root/Agent_Sandbox/benchmark/configs/runtime.env").read_text().splitlines():
  if "=" in ln and not ln.strip().startswith("#"):
    k,v=ln.split("=",1); vals[k]=v
assert len(vals.get("OPEN_SANDBOX_API_KEY",""))>=16, "API key still empty"
print("api_key_len_ok", len(vals["OPEN_SANDBOX_API_KEY"]))
PY
cd /root/Agent_Sandbox
python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl --required-memory 4Gi --margin-memory 512Mi
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
curl -fsS http://127.0.0.1:8080/health
echo
echo BATCH_RETRY_PREFLIGHT_OK
REMOTE
grep -q BATCH_RETRY_PREFLIGHT_OK "$EVID/batch_retry_preflight.log" || fail "batch retry preflight failed"
python3 - <<PY || fail "capacity failed"
import json,re
from pathlib import Path
text=Path("$EVID/batch_retry_preflight.log").read_text()
doc=json.loads(re.search(r'\{[\s\S]*?\n\}', text[text.find('"ok"')-5:]).group(0)) if False else None
# simpler parse: find last JSON-looking block with ok
import re
ms=list(re.finditer(r'\{\s*"ok":\s*(true|false)[\s\S]*?\n\}', text))
assert ms, "no capacity json"
# use full capacity output - read from known structure
idx=text.find('"ok":')
# fallback: check free_gi line printed earlier style
if '"ok": true' not in text and '"ok":true' not in text:
  # try load largest json
  m=re.search(r'\{\n  "ok": true[\s\S]*?\n\}', text)
  assert m, text[-500:]
print("capacity_json_ok")
PY

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_batch_retry_${STAMP}"
CP_PRESERVE="/root/preserve/matrix_batch_retry_${STAMP}"
echo "$STAMP" > "$EVID/batch_retry_stamp.txt"
say "phase=batch_matrix out=$OUT_ROOT"

"${SSH[@]}" "root@$CP" "mkdir -p $CP_PRESERVE /root/Agent_Sandbox/$OUT_ROOT"
(
  while true; do
    rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_batch_retry_${STAMP}/" 2>/dev/null || true
    rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_batch_retry_${STAMP}_results/" 2>/dev/null || true
    sleep 30
  done
) &
SYNC_PID=$!

set +e
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/batch_retry.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
export GIT_SHA=$GIT_SHA
export STRATUM_HOST_CLASS=vm
export PRESERVE_DIR=$CP_PRESERVE
export REQUIRE_PRESERVE=1
export STOP_ON_FAIL=1
export REQUIRE_TRACE=1
export APPROVE_REPEATS=0
export PLATFORMS="opensandbox_batch"
export MODES="reference idle"
export CONFIG=/root/Agent_Sandbox/$CONFIG
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
export OUT_ROOT=/root/Agent_Sandbox/$OUT_ROOT
# Force freeze tip after sourcing env file inside matrix script by exporting again via wrapper:
# run_controlled_matrix sources ENV_FILE first; ensure key non-empty there already.
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
mkdir -p "\$OUT_ROOT" "\$PRESERVE_DIR"
cd /root/Agent_Sandbox
# Pre-source and verify key before matrix
set -a
source "\$ENV_FILE"
set +a
python3 -c 'import os; assert len(os.environ.get("OPEN_SANDBOX_API_KEY",""))>=16'
export GIT_SHA=$GIT_SHA
which python3; python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
REMOTE
MATRIX_RC=${PIPESTATUS[0]}
set -e

kill "$SYNC_PID" 2>/dev/null || true
wait "$SYNC_PID" 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_batch_retry_${STAMP}" "$PRESERVE/matrix_batch_retry_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_batch_retry_${STAMP}/" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_batch_retry_${STAMP}_results/" || fail "rsync batch retry failed"

python3 - <<PY || fail "Batch retry not all PASS"
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_batch_retry_${STAMP}_results")
accs=sorted(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
assert len(accs)>=2, accs
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
  assert d.get("verdict")=="PASS", d
gate=json.loads((root/"validation_gate.json").read_text())
print("gate_pass", gate.get("gate_pass"))
assert gate.get("gate_pass") is True
print("BATCH_RETRY_OK")
PY
[[ "$MATRIX_RC" == "0" ]] || fail "matrix remote exit $MATRIX_RC"
grep -q 'MATRIX_EXIT=0' "$EVID/batch_retry.console.log" || fail "MATRIX_EXIT not 0"

{
  echo "status=PASS_WITH_BATCH_RETRY"
  echo "git_sha=$GIT_SHA"
  echo "job=$JOB_ID"
  echo "preserve=$PRESERVE"
  echo "eight_cell_stamp=20261214T150902Z"
  echo "eight_cell_note=6/8 PASS; batch ref FAIL MISSING_API_KEY"
  echo "batch_retry_stamp=$STAMP"
  echo "at=$(date -Is)"
  echo "platforms=native_pod,substrate,agent_sandbox,opensandbox_batch"
  echo "approve_repeats=0"
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=batch_retry_done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
