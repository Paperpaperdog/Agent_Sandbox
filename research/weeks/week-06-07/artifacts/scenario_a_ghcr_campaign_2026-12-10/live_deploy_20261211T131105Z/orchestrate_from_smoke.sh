#!/usr/bin/env bash
set -euo pipefail
EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)
KEY=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day/.ephemeral_ssh/id_ed25519_reservation
CP=10.158.32.1
SSH=(ssh -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
LOG="$EVID/orchestrate_resume.log"
say(){ echo "$(date -Is) $*" | tee -a "$LOG"; }
fail(){ say "FAIL: $*"; echo "status=FAILED" > "$EVID/CAMPAIGN_STATUS.txt"; echo "error=$*" >> "$EVID/CAMPAIGN_STATUS.txt"; echo "at=$(date -Is)" >> "$EVID/CAMPAIGN_STATUS.txt"; exit 1; }

say "phase=smoke git_sha=$GIT_SHA"
scp -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
  "$EVID/run_substrate_smoke.sh" root@$CP:/root/run_substrate_smoke.sh

SMOKE_OUT="results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)"
say "smoke_out=$SMOKE_OUT"
"${SSH[@]}" root@$CP "chmod +x /root/run_substrate_smoke.sh; export KUBECONFIG=/etc/kubernetes/admin.conf PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH PYTHONPATH=/root/Agent_Sandbox GIT_SHA=$GIT_SHA PRESERVE_DIR=/root/preserve/smoke SMOKE_OUT=$SMOKE_OUT; mkdir -p /root/preserve/smoke /root/Agent_Sandbox/$SMOKE_OUT; bash /root/run_substrate_smoke.sh" \
  2>&1 | tee "$EVID/smoke.console.log"
grep -q '"ok": true' "$EVID/smoke.console.log" || fail "smoke failed"
mkdir -p "$PRESERVE/smoke"
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  "root@$CP:/root/Agent_Sandbox/$SMOKE_OUT/" \
  "root@$CP:/root/preserve/smoke/" \
  "$PRESERVE/smoke/" || fail "smoke preserve rsync failed"
test -n "$(find "$PRESERVE/smoke" -name smoke_report.json 2>/dev/null | head -1)" || fail "smoke report missing in preserve"
say "phase=smoke_ok"

say "phase=four_cell"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_ghcr_validation_${STAMP}"
CP_PRESERVE="/root/preserve/matrix_${STAMP}"
"${SSH[@]}" root@$CP "mkdir -p $CP_PRESERVE /root/Agent_Sandbox/$OUT_ROOT"
(
  while true; do
    rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
      "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" 2>/dev/null || true
    rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
      "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" 2>/dev/null || true
    sleep 20
  done
) &
SYNC_PID=$!

"${SSH[@]}" root@$CP "bash -lc '
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
export GIT_SHA=$GIT_SHA
export PRESERVE_DIR=$CP_PRESERVE
export REQUIRE_PRESERVE=1
export STOP_ON_FAIL=1
export REQUIRE_TRACE=1
export PLATFORMS=\"native_pod substrate\"
export MODES=\"reference idle\"
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
export OUT_ROOT=$OUT_ROOT
cd /root/Agent_Sandbox
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
'" 2>&1 | tee "$EVID/four_cell.console.log"
kill $SYNC_PID 2>/dev/null || true
wait $SYNC_PID 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || fail "final matrix preserve rsync failed"
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" || fail "final results rsync failed"

python3 - <<PY | tee "$EVID/four_cell_summary.json"
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
rows=[]
for p in sorted(root.glob("*.acceptance.json")):
  d=json.loads(p.read_text())
  rows.append({"file":p.name,"verdict":d.get("verdict"),"reasons":d.get("reasons")})
gate=root/"validation_gate.json"
gate_doc=json.loads(gate.read_text()) if gate.exists() else None
print(json.dumps({"cells":rows,"gate":gate_doc}, indent=2))
PY

if grep -q 'STOPPING:' "$EVID/four_cell.console.log"; then
  say "phase=matrix_stopped_on_fail"
  echo "status=STOPPED_ON_FAIL" > "$EVID/CAMPAIGN_STATUS.txt"
else
  GATE_PASS=$(python3 -c 'import json; g=json.load(open("'"$EVID"'/four_cell_summary.json")).get("gate") or {}; print(bool(g.get("gate_pass")))')
  if grep -q 'MATRIX_EXIT=0' "$EVID/four_cell.console.log" || [[ "$GATE_PASS" == True ]]; then
    echo "status=PASS" > "$EVID/CAMPAIGN_STATUS.txt"
  else
    echo "status=COMPLETE_WITH_FAILURES" > "$EVID/CAMPAIGN_STATUS.txt"
  fi
fi
echo "finished_at=$(date -Is)" >> "$EVID/CAMPAIGN_STATUS.txt"
echo "preserve=$PRESERVE" >> "$EVID/CAMPAIGN_STATUS.txt"
echo "out_root=$OUT_ROOT" >> "$EVID/CAMPAIGN_STATUS.txt"
echo "matrix_stamp=$STAMP" >> "$EVID/CAMPAIGN_STATUS.txt"
say "CAMPAIGN_DONE"
echo DONE > "$EVID/CAMPAIGN_DONE"
