#!/usr/bin/env bash
set -euo pipefail
EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=ea1e753b5021f8848390e56bbdbeb56449c26f88
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
SUBSTRATE_PIN=90c70ed99d806e449f2061c81c67e1be0adc6e67
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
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
CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
W=10.158.28.2

say "phase=resume_from_preflight git_sha=$GIT_SHA"

# Re-confirm capacity still OK
say "phase=capacity_recheck"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/capacity_preflight_resume.json"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:$PATH"
export PYTHONPATH=/root/Agent_Sandbox
cd /root/Agent_Sandbox
python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl --required-memory 4Gi --margin-memory 512Mi
REMOTE
python3 - <<PY || fail "capacity recheck failed"
import json,re
from pathlib import Path
text=Path("$EVID/capacity_preflight_resume.json").read_text()
m=re.search(r'\{[\s\S]*\}\s*$', text.strip())
doc=json.loads(m.group(0))
assert doc.get("ok") is True, doc
print("capacity_ok", doc["workers"][0]["verdict"]["free_gi"])
PY

say "phase=preflight_suite"
mkdir -p "$EVID/preflight"
"${SSH[@]}" "root@$CP" bash -s <<PRE 2>&1 | tee "$EVID/preflight/preflight.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
hash -r
which python3
python3 --version
python3 -c 'import sys; v=f"{sys.version_info.major}.{sys.version_info.minor}"; print(v); assert v=="3.14"'
kubectl get nodes -o wide
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@$W \
  'hostname; mount | grep cgroup2; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || true; echo CGROUP_OK'
ctr -n k8s.io images pull '$IMAGE'
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@$W \
  "ctr -n k8s.io images pull '$IMAGE'"
ctr -n k8s.io images ls | grep 6103c724 | head -2
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@$W \
  "ctr -n k8s.io images ls | grep 6103c724 | head -2"
cd /root/Agent_Sandbox
git config --global --add safe.directory /root/Agent_Sandbox || true
TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD)
echo TREE_SHA=\$TREE
test "\$TREE" = "$GIT_SHA"
python3 - <<'PY'
import hashlib, json, os, subprocess, yaml
from pathlib import Path
cfg_path=Path("benchmark/configs/scenario_a_ghcr_status_api.yaml")
raw=cfg_path.read_text()
cfg=yaml.safe_load(raw)
doc={
  "git_sha": subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip(),
  "config_sha256": hashlib.sha256(raw.encode()).hexdigest(),
  "image": (cfg.get("workload") or {}).get("image"),
  "trace_sha256": (cfg.get("workload") or {}).get("trace_sha256"),
  "idle_gap_seconds": (cfg.get("workload") or {}).get("idle_gap_seconds"),
  "resources": cfg.get("resources"),
  "platforms": sorted((cfg.get("platform") or {}).keys()),
  "python": os.popen("python3 --version").read().strip(),
  "substrate_expected_commit": "90c70ed99d806e449f2061c81c67e1be0adc6e67",
}
Path("/root/preserve/effective_platform_config.json").write_text(json.dumps(doc, indent=2)+"\n")
print(json.dumps(doc, indent=2))
PY
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -q
echo PREFLIGHT_OK
PRE
grep -q PREFLIGHT_OK "$EVID/preflight/preflight.console.log" || fail "preflight suite failed"
grep -q CGROUP_OK "$EVID/preflight/preflight.console.log" || fail "cgroup v2 check failed"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/effective_platform_config.json" "$EVID/" || true
cp -a "$EVID/preflight" "$PRESERVE/preflight" || fail "preflight preserve copy failed"
cp -a "$EVID/effective_platform_config.json" "$PRESERVE/" 2>/dev/null || true
say "phase=preflight_ok"

say "phase=smoke"
scp "${ssh_opts[@]}" "$EVID/run_substrate_smoke.sh" "root@$CP:/root/run_substrate_smoke.sh"
SMOKE_OUT="results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)"
"${SSH[@]}" "root@$CP" "chmod +x /root/run_substrate_smoke.sh; export KUBECONFIG=/etc/kubernetes/admin.conf PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH PYTHONPATH=/root/Agent_Sandbox GIT_SHA=$GIT_SHA PRESERVE_DIR=/root/preserve/smoke SMOKE_OUT=$SMOKE_OUT; mkdir -p /root/preserve/smoke /root/Agent_Sandbox/$SMOKE_OUT; bash /root/run_substrate_smoke.sh" \
  2>&1 | tee "$EVID/smoke.console.log"
grep -q '"ok": true' "$EVID/smoke.console.log" || fail "smoke failed"
mkdir -p "$PRESERVE/smoke"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$SMOKE_OUT/" "root@$CP:/root/preserve/smoke/" "$PRESERVE/smoke/" || fail "smoke preserve rsync failed"
test -n "$(find "$PRESERVE/smoke" -name smoke_report.json 2>/dev/null | head -1)" || fail "smoke report missing"
say "phase=smoke_ok"

rem_h=$(python3 - <<'PY'
from datetime import datetime, timezone, timedelta
start=datetime(2026,12,14,13,53,31,tzinfo=timezone(timedelta(hours=1)))
now=datetime.now(timezone(timedelta(hours=1)))
print((start+timedelta(hours=8)-now).total_seconds()/3600)
PY
)
say "phase=walltime_before_matrix remaining_h=$rem_h"
python3 -c "import sys; sys.exit(0 if float('$rem_h') >= 2.0 else 1)" || fail "insufficient walltime remaining_h=$rem_h"

say "phase=eight_cell"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT="results/scenario_a_vm_eight_cell_${STAMP}"
CP_PRESERVE="/root/preserve/matrix_${STAMP}"
echo "$STAMP" > "$EVID/matrix_stamp.txt"
echo "$OUT_ROOT" > "$EVID/matrix_out_root.txt"
"${SSH[@]}" "root@$CP" "mkdir -p $CP_PRESERVE /root/Agent_Sandbox/$OUT_ROOT"
(
  while true; do
    rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" 2>/dev/null || true
    rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" 2>/dev/null || true
    sleep 30
  done
) &
SYNC_PID=$!

set +e
"${SSH[@]}" "root@$CP" "bash -lc '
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
export PLATFORMS=\"native_pod substrate agent_sandbox opensandbox_batch\"
export MODES=\"reference idle\"
export CONFIG=/root/Agent_Sandbox/$CONFIG
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
export OUT_ROOT=$OUT_ROOT
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f \"port-forward.*opensandbox-server\" 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
cd /root/Agent_Sandbox
which python3; python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
'" 2>&1 | tee "$EVID/eight_cell.console.log"
MATRIX_RC=${PIPESTATUS[0]}
set -e

kill "$SYNC_PID" 2>/dev/null || true
wait "$SYNC_PID" 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" || fail "final results rsync failed"

python3 - <<PY || fail "eight-cell gate not PASS"
import json
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
accs=sorted(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
assert len(accs) >= 8, len(accs)
fails=[]
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
  if d.get("verdict") != "PASS":
    fails.append((p.name, d.get("verdict")))
vg=root/"validation_gate.json"
gate=json.loads(vg.read_text())
print("gate_pass", gate.get("gate_pass"), gate.get("verdict_counts"))
for name in ("vm_stratum_gate.json", "stratum_validation_gate.json"):
  sp=root/name
  if sp.is_file():
    print(name, json.loads(sp.read_text()))
if fails or not gate.get("gate_pass"):
  raise SystemExit(1)
print("EIGHT_CELL_OK")
PY
[[ "$MATRIX_RC" == "0" ]] || fail "matrix remote exit $MATRIX_RC"
grep -q 'MATRIX_EXIT=0' "$EVID/eight_cell.console.log" || fail "MATRIX_EXIT not 0"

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
  echo "resume=from_preflight"
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
