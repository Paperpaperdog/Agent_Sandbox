#!/usr/bin/env bash
set -euo pipefail
EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)
KEY=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day/.ephemeral_ssh/id_ed25519_reservation
CP=10.158.32.1
W=10.158.32.2
SSH=(ssh -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
LOG="$EVID/orchestrate.log"
say(){ echo "$(date -Is) $*" | tee -a "$LOG"; }
fail(){ say "FAIL: $*"; echo "status=FAILED" > "$EVID/CAMPAIGN_STATUS.txt"; echo "error=$*" >> "$EVID/CAMPAIGN_STATUS.txt"; echo "at=$(date -Is)" >> "$EVID/CAMPAIGN_STATUS.txt"; exit 1; }

say "phase=wait_substrate"
for i in $(seq 1 120); do
  st=$("${SSH[@]}" root@$CP 'if pgrep -f "deploy/substrate/deploy-all.sh" >/dev/null; then echo RUNNING; else echo EXITED; fi')
  tail=$("${SSH[@]}" root@$CP 'tail -1 /root/preserve/substrate-deploy-all.log' || true)
  say "substrate_poll=$i state=$st tail=$tail"
  if [[ "$st" == EXITED ]]; then
    break
  fi
  sleep 30
done
"${SSH[@]}" root@$CP 'tail -80 /root/preserve/substrate-deploy-all.log' > "$EVID/substrate_day_final.txt" || true
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  root@$CP:/root/preserve/substrate-deploy-all.log "$EVID/" || true
if ! grep -q 'lifecycle verification passed' "$EVID/substrate_day_final.txt"; then
  # also accept "deployment completed" + verify section
  if ! grep -q 'lifecycle verification passed' "$EVID/substrate-deploy-all.log" 2>/dev/null; then
    fail "substrate deploy did not pass lifecycle verification"
  fi
fi
say "phase=substrate_ok"

say "phase=preflight"
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
mkdir -p "$EVID/preflight" "$PRESERVE/preflight_probe"
# preserve probe
echo "probe $(date -Is)" > "$PRESERVE/preflight_probe/ok.txt"
test -f "$PRESERVE/preflight_probe/ok.txt" || fail "preserve_dir not writable"

"${SSH[@]}" root@$CP "bash -s" <<PRE 2>&1 | tee "$EVID/preflight/preflight.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
kubectl get nodes -o wide
ssh -o BatchMode=yes -o StrictHostKeyChecking=no root@$W 'mount | grep cgroup2; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || true; echo CGROUP_OK'
ctr -n k8s.io images pull '$IMAGE'
ssh -o BatchMode=yes -o StrictHostKeyChecking=no root@$W "ctr -n k8s.io images pull '$IMAGE'"
cd /root/Agent_Sandbox
git config --global --add safe.directory /root/Agent_Sandbox || true
TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD)
echo TREE_SHA=\$TREE
test "\$TREE" = "$GIT_SHA"
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
echo PREFLIGHT_OK
PRE
grep -q PREFLIGHT_OK "$EVID/preflight/preflight.console.log" || fail "preflight failed"
say "phase=preflight_ok"

say "phase=smoke"
# ensure smoke script on CP
scp -i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
  "$EVID/run_substrate_smoke.sh" root@$CP:/root/run_substrate_smoke.sh
# NFS preserve via frontend path is NOT on CP - smoke preserve must go to frontend
# Mount: CP cannot write /home/bjin. So smoke OUT on CP then rsync to PRESERVE.
SMOKE_OUT="results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)"
"${SSH[@]}" root@$CP "chmod +x /root/run_substrate_smoke.sh; export KUBECONFIG=/etc/kubernetes/admin.conf PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH PYTHONPATH=/root/Agent_Sandbox GIT_SHA=$GIT_SHA PRESERVE_DIR=/root/preserve/smoke SMOKE_OUT=$SMOKE_OUT; mkdir -p /root/preserve/smoke; bash /root/run_substrate_smoke.sh" \
  2>&1 | tee "$EVID/smoke.console.log"
grep -q '"ok": true' "$EVID/smoke.console.log" || fail "smoke failed"
# rsync smoke artifacts to durable PRESERVE
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  root@$CP:/root/Agent_Sandbox/$SMOKE_OUT/ \
  root@$CP:/root/preserve/smoke/ \
  "$PRESERVE/smoke/" || fail "smoke preserve rsync failed"
test -f "$PRESERVE/smoke/smoke_report.json" || test -n "$(find "$PRESERVE/smoke" -name smoke_report.json | head -1)" || fail "smoke report missing in preserve"
say "phase=smoke_ok"

say "phase=four_cell"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_ghcr_validation_${STAMP}"
# PRESERVE on CP is ephemeral; use CP /root/preserve then rsync each cell via wrapper
# Patch approach: set PRESERVE_DIR on CP to /root/preserve/matrix_${STAMP} and continuously rsync from frontend? 
# Better: run matrix on CP with PRESERVE_DIR=/root/preserve/matrix_$STAMP, then after each... matrix already preserves locally.
# We'll rsync the preserve dir from CP to frontend NFS after matrix AND also poll-copy during.
CP_PRESERVE="/root/preserve/matrix_${STAMP}"
"${SSH[@]}" root@$CP "mkdir -p $CP_PRESERVE $OUT_ROOT"
# background syncer
(
  while true; do
    rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
      root@$CP:$CP_PRESERVE/ "$PRESERVE/matrix_${STAMP}/" 2>/dev/null || true
    rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
      root@$CP:/root/Agent_Sandbox/$OUT_ROOT/ "$PRESERVE/matrix_${STAMP}_results/" 2>/dev/null || true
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
# final rsync
mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  root@$CP:$CP_PRESERVE/ "$PRESERVE/matrix_${STAMP}/" || fail "final matrix preserve rsync failed"
rsync -az -e "ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
  root@$CP:/root/Agent_Sandbox/$OUT_ROOT/ "$PRESERVE/matrix_${STAMP}_results/" || fail "final results rsync failed"

# summarize verdicts
python3 - <<PY | tee "$EVID/four_cell_summary.json"
import json,glob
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
  if grep -q 'MATRIX_EXIT=0' "$EVID/four_cell.console.log" || [[ $(python3 -c 'import json;print(json.load(open("'"$EVID"'/four_cell_summary.json"))["gate"] and json.load(open("'"$EVID"'/four_cell_summary.json"))["gate"].get("gate_pass"))') == True ]]; then
    echo "status=PASS" > "$EVID/CAMPAIGN_STATUS.txt"
  else
    echo "status=COMPLETE_WITH_FAILURES" > "$EVID/CAMPAIGN_STATUS.txt"
  fi
fi
echo "finished_at=$(date -Is)" >> "$EVID/CAMPAIGN_STATUS.txt"
echo "preserve=$PRESERVE" >> "$EVID/CAMPAIGN_STATUS.txt"
echo "out_root=$OUT_ROOT" >> "$EVID/CAMPAIGN_STATUS.txt"
say "CAMPAIGN_DONE"
echo DONE > "$EVID/CAMPAIGN_DONE"
