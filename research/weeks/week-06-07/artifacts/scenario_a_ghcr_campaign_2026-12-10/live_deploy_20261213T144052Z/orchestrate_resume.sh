#!/usr/bin/env bash
# Full live validation orchestrator for stamp 20261211T161019Z.
# Waits for EnOSlib 01-deploy.sh, then: rsync tip → Substrate 90c70ed →
# preflight → smoke → four-cell → durable preserve → status → optional oardel.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
SUBSTRATE_PIN=90c70ed99d806e449f2061c81c67e1be0adc6e67
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
JOB_ID=${JOB_ID:-$(cat /tmp/scenario_a_oar_job.txt 2>/dev/null || true)}
JOB_ID=${JOB_ID:?JOB_ID or /tmp/scenario_a_oar_job.txt required}
DEPLOY_PID_FILE=${DEPLOY_PID_FILE:-/tmp/scenario_a_enoslib_deploy.pid}

LOG="$EVID/orchestrate.log"
mkdir -p "$EVID" "$PRESERVE"
say(){ echo "$(date -Is) $*" | tee -a "$LOG"; }
fail(){
  say "FAIL: $*"
  {
    echo "status=FAILED"
    echo "error=$*"
    echo "at=$(date -Is)"
    echo "git_sha=$GIT_SHA"
    echo "preserve=$PRESERVE"
    echo "job=$JOB_ID"
  } > "$EVID/CAMPAIGN_STATUS.txt"
  exit 1
}

ssh_opts=(-i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SSH=(ssh "${ssh_opts[@]}")
RSYNC_SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"

say "phase=resume_after_substrate_already_passed"
CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
W=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/all_node_list")
while read -r h; do
  [[ -n "$h" && "$h" != "$CP" ]] && W=$h && break
done < "$DEPLOY_DIR/all_node_list"
say "phase=nodes CP=$CP W=$W"

"${SSH[@]}" "root@$CP" 'tail -120 /root/preserve/substrate-deploy-all.log' > "$EVID/substrate_deploy_final.txt" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/substrate-deploy-all.log" "$EVID/" || true
if ! grep -q 'lifecycle verification passed' "$EVID/substrate_deploy_final.txt" \
  && ! grep -q 'lifecycle verification passed' "$EVID/substrate-deploy-all.log" 2>/dev/null; then
  fail "substrate deploy did not pass lifecycle verification"
fi
say "phase=substrate_ok"

# --- Preflight: nodes, worker SSH, cgroup v2, GHCR, GIT_SHA, offline tests ---
say "phase=preflight"
mkdir -p "$EVID/preflight"
"${SSH[@]}" "root@$CP" "bash -s" <<PRE 2>&1 | tee "$EVID/preflight/preflight.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
kubectl get nodes -o wide
ssh -n -o BatchMode=yes -o StrictHostKeyChecking=no root@$W 'hostname; mount | grep cgroup2; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || true; echo CGROUP_OK'
ctr -n k8s.io images pull '$IMAGE'
ssh -n -o BatchMode=yes -o StrictHostKeyChecking=no root@$W "ctr -n k8s.io images pull '$IMAGE'"
cd /root/Agent_Sandbox
git config --global --add safe.directory /root/Agent_Sandbox || true
TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD)
echo TREE_SHA=\$TREE
test "\$TREE" = "$GIT_SHA"
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
echo PREFLIGHT_OK
PRE
grep -q PREFLIGHT_OK "$EVID/preflight/preflight.console.log" || fail "preflight failed"
grep -q CGROUP_OK "$EVID/preflight/preflight.console.log" || fail "cgroup v2 check failed"
rsync -az -e "$RSYNC_SSH" \
  "root@$CP:/root/Agent_Sandbox/" \
  --include 'benchmark/tests/***' --include 'benchmark/***' --exclude '*' \
  "$PRESERVE/preflight_src_probe/" 2>/dev/null || true
cp -a "$EVID/preflight" "$PRESERVE/preflight" || fail "preflight preserve copy failed"
say "phase=preflight_ok"

# --- Phase 2: Substrate smoke ---
say "phase=smoke"
scp "${ssh_opts[@]}" "$EVID/run_substrate_smoke.sh" "root@$CP:/root/run_substrate_smoke.sh"
SMOKE_OUT="results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)"
"${SSH[@]}" "root@$CP" "chmod +x /root/run_substrate_smoke.sh; export KUBECONFIG=/etc/kubernetes/admin.conf PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH PYTHONPATH=/root/Agent_Sandbox GIT_SHA=$GIT_SHA PRESERVE_DIR=/root/preserve/smoke SMOKE_OUT=$SMOKE_OUT; mkdir -p /root/preserve/smoke /root/Agent_Sandbox/$SMOKE_OUT; bash /root/run_substrate_smoke.sh" \
  2>&1 | tee "$EVID/smoke.console.log"
grep -q '"ok": true' "$EVID/smoke.console.log" || fail "smoke failed"
mkdir -p "$PRESERVE/smoke"
rsync -az -e "$RSYNC_SSH" \
  "root@$CP:/root/Agent_Sandbox/$SMOKE_OUT/" \
  "root@$CP:/root/preserve/smoke/" \
  "$PRESERVE/smoke/" || fail "smoke preserve rsync failed"
test -n "$(find "$PRESERVE/smoke" -name smoke_report.json 2>/dev/null | head -1)" || fail "smoke report missing in preserve"
say "phase=smoke_ok"

# --- Phase 3: four-cell ---
say "phase=four_cell"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_ghcr_validation_${STAMP}"
CP_PRESERVE="/root/preserve/matrix_${STAMP}"
"${SSH[@]}" "root@$CP" "mkdir -p $CP_PRESERVE /root/Agent_Sandbox/$OUT_ROOT"
(
  while true; do
    rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" 2>/dev/null || true
    rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" 2>/dev/null || true
    sleep 20
  done
) &
SYNC_PID=$!

set +e
"${SSH[@]}" "root@$CP" "bash -lc '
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
MATRIX_RC=${PIPESTATUS[0]}
set -e
kill $SYNC_PID 2>/dev/null || true
wait $SYNC_PID 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || fail "final matrix preserve rsync failed"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" || fail "final results rsync failed"

# Verify primary artifact classes recoverable
set +e
python3 - <<PY | tee "$EVID/preserve_verify.json"
import json, sys
from pathlib import Path
root = Path("$PRESERVE/matrix_${STAMP}_results")
checks = {
  "acceptance": list(root.rglob("*.acceptance.json")),
  "events": list(root.rglob("*events*")),
  "resources": list(root.rglob("*resource*")),
  "meta": list(root.rglob("*meta*")),
  "console": list(root.rglob("*.console.log")) + list(root.rglob("*console*")),
  "gate": list(root.rglob("validation_gate.json")),
}
summary = {k: [str(p.relative_to(root)) for p in v] for k,v in checks.items()}
ok = all(len(checks[k]) > 0 for k in ("acceptance","events","meta"))
print(json.dumps({"ok": ok, "counts": {k: len(v) for k,v in checks.items()}, "files": summary}, indent=2))
sys.exit(0 if ok else 2)
PY
PV_RC=${PIPESTATUS[0]}
set -e
[[ "$PV_RC" -eq 0 ]] || fail "preserve verification incomplete"

python3 - <<PY | tee "$EVID/four_cell_summary.json"
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
rows=[]
for p in sorted(root.glob("*.acceptance.json")):
  d=json.loads(p.read_text())
  rows.append({"file":p.name,"verdict":d.get("verdict"),"reasons":d.get("reasons"),"classification":d.get("classification") or d.get("failure_class")})
for p in sorted(root.rglob("*.acceptance.json")):
  if p.name in {r["file"] for r in rows}:
    continue
  d=json.loads(p.read_text())
  rows.append({"file":str(p.relative_to(root)),"verdict":d.get("verdict"),"reasons":d.get("reasons"),"classification":d.get("classification") or d.get("failure_class")})
gate=root/"validation_gate.json"
gate_doc=json.loads(gate.read_text()) if gate.exists() else None
print(json.dumps({"cells":rows,"gate":gate_doc,"matrix_rc":$MATRIX_RC}, indent=2))
PY

if grep -q 'STOPPING:' "$EVID/four_cell.console.log"; then
  say "phase=matrix_stopped_on_fail"
  STATUS=STOPPED_ON_FAIL
else
  GATE_PASS=$(python3 -c 'import json; g=json.load(open("'"$EVID"'/four_cell_summary.json")).get("gate") or {}; print(bool(g.get("gate_pass")))')
  if grep -q 'MATRIX_EXIT=0' "$EVID/four_cell.console.log" || [[ "$GATE_PASS" == True ]]; then
    STATUS=PASS
  else
    STATUS=COMPLETE_WITH_FAILURES
  fi
fi

{
  echo "status=$STATUS"
  echo "finished_at=$(date -Is)"
  echo "preserve=$PRESERVE"
  echo "out_root=$OUT_ROOT"
  echo "matrix_stamp=$STAMP"
  echo "git_sha=$GIT_SHA"
  echo "job=$JOB_ID"
  echo "substrate_pin=$SUBSTRATE_PIN"
  echo "cp=$CP"
  echo "worker=$W"
} > "$EVID/CAMPAIGN_STATUS.txt"
say "CAMPAIGN_STATUS=$STATUS"
echo DONE > "$EVID/CAMPAIGN_DONE"
say "phase=campaign_pipeline_done"

# Release only after preserve confirmed
say "phase=release_reservation"
oardel "$JOB_ID" 2>&1 | tee -a "$EVID/oardel.log" || say "oardel warning (job may already be gone)"
say "phase=all_done"
