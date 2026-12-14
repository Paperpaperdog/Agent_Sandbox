#!/usr/bin/env bash
set -euo pipefail
EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=ea1e753b5021f8848390e56bbdbeb56449c26f88
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
SUBSTRATE_PIN=90c70ed99d806e449f2061c81c67e1be0adc6e67
JOB_ID=4385937
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
LOG="$EVID/orchestrate.log"
say(){ echo "$(date -Is) $*" | tee -a "$LOG"; }
fail(){
  say "FAIL: $*"
  { echo "status=FAILED"; echo "error=$*"; echo "at=$(date -Is)"; echo "git_sha=$GIT_SHA"; echo "preserve=$PRESERVE"; echo "job=$JOB_ID"; } > "$EVID/CAMPAIGN_STATUS.txt"
  exit 1
}
ssh_opts=(-i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SSH=(ssh "${ssh_opts[@]}")
RSYNC_SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
CP=10.158.28.1

rem_h=$(python3 - <<'PY'
from datetime import datetime, timezone, timedelta
start=datetime(2026,12,14,13,53,31,tzinfo=timezone(timedelta(hours=1)))
now=datetime.now(timezone(timedelta(hours=1)))
print((start+timedelta(hours=8)-now).total_seconds()/3600)
PY
)
say "phase=matrix_only_start remaining_h=$rem_h"
python3 -c "import sys; sys.exit(0 if float('$rem_h') >= 2.0 else 1)" || fail "insufficient walltime remaining_h=$rem_h"

# Capacity recheck
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/capacity_preflight_matrix.json"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:$PATH"
export PYTHONPATH=/root/Agent_Sandbox
cd /root/Agent_Sandbox
python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl --required-memory 4Gi --margin-memory 512Mi
REMOTE
python3 - <<PY || fail "capacity check before matrix failed"
import json,re
from pathlib import Path
text=Path("$EVID/capacity_preflight_matrix.json").read_text()
doc=json.loads(re.search(r'\{[\s\S]*\}\s*$', text.strip()).group(0))
assert doc.get("ok") is True
print("free_gi", doc["workers"][0]["verdict"]["free_gi"])
PY

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_vm_eight_cell_${STAMP}"
CP_PRESERVE="/root/preserve/matrix_${STAMP}"
echo "$STAMP" > "$EVID/matrix_stamp.txt"
echo "$OUT_ROOT" > "$EVID/matrix_out_root.txt"
say "phase=eight_cell out=$OUT_ROOT preserve=$CP_PRESERVE"

"${SSH[@]}" "root@$CP" "mkdir -p $CP_PRESERVE /root/Agent_Sandbox/$OUT_ROOT /root/preserve"
(
  while true; do
    rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" 2>/dev/null || true
    rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" 2>/dev/null || true
    sleep 30
  done
) &
SYNC_PID=$!

set +e
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/eight_cell.console.log"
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
export PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch"
export MODES="reference idle"
export CONFIG=/root/Agent_Sandbox/$CONFIG
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
# Force freeze tip after any env-file side effects
export GIT_SHA=ea1e753b5021f8848390e56bbdbeb56449c26f88
export OUT_ROOT=/root/Agent_Sandbox/$OUT_ROOT
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
mkdir -p "\$OUT_ROOT" "\$PRESERVE_DIR"
cd /root/Agent_Sandbox
hash -r
which python3
python3 --version
TREE=\$(git rev-parse HEAD)
echo TREE=\$TREE
test "\$TREE" = "$GIT_SHA"
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
REMOTE
MATRIX_RC=${PIPESTATUS[0]}
set -e

kill "$SYNC_PID" 2>/dev/null || true
wait "$SYNC_PID" 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" \
  || fail "final results rsync failed"

# Always record whatever we got
python3 - <<PY
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
accs=sorted(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
vg=root/"validation_gate.json"
if vg.is_file():
  gate=json.loads(vg.read_text())
  print("gate_pass", gate.get("gate_pass"), gate.get("verdict_counts"))
for name in ("vm_stratum_gate.json", "stratum_validation_gate.json"):
  sp=root/name
  if sp.is_file():
    print(name, json.dumps(json.loads(sp.read_text()))[:300])
PY

[[ "$MATRIX_RC" == "0" ]] || fail "matrix remote exit $MATRIX_RC"
grep -q 'MATRIX_EXIT=0' "$EVID/eight_cell.console.log" || fail "MATRIX_EXIT not 0"

python3 - <<PY || fail "eight-cell gate not PASS"
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
accs=sorted(root.glob("*.acceptance.json"))
assert len(accs) >= 8, len(accs)
for p in accs:
  d=json.loads(p.read_text())
  assert d.get("verdict")=="PASS", (p.name, d.get("verdict"))
gate=json.loads((root/"validation_gate.json").read_text())
assert gate.get("gate_pass") is True
print("EIGHT_CELL_OK")
PY

{
  echo "status=PASS"
  echo "git_sha=$GIT_SHA"
  echo "job=$JOB_ID"
  echo "preserve=$PRESERVE"
  echo "matrix_stamp=$STAMP"
  echo "out_root=$OUT_ROOT"
  echo "at=$(date -Is)"
  echo "platforms=native_pod,substrate,agent_sandbox,opensandbox_batch"
  echo "approve_repeats=0"
  echo "substrate_pin=$SUBSTRATE_PIN"
  echo "resume=matrix_only"
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
