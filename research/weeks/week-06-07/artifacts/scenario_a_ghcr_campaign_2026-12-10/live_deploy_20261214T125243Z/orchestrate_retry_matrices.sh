#!/usr/bin/env bash
# Retry AS + Batch matrices after OpenSandbox memory relief (gateway×1, requests 512Mi).
# Preserves prior FAIL evidence; uses unique OUT/PRESERVE stamps.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=2b5ec12ab2322cae7fec5267198517cb610af7d6
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
JOB_ID=${JOB_ID:-$(cat /tmp/scenario_a_oar_job.txt 2>/dev/null || true)}
JOB_ID=${JOB_ID:?JOB_ID required}
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml

LOG="$EVID/orchestrate_retry.log"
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
    echo "retry=memory_relief"
  } > "$EVID/CAMPAIGN_STATUS.txt"
  exit 1
}

ssh_opts=(-i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SSH=(ssh "${ssh_opts[@]}")
RSYNC_SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"

CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
say "phase=retry_start git_sha=$GIT_SHA job=$JOB_ID CP=$CP note=opensandbox_memory_relief"

# Preflight: mem headroom + image + port-forward
say "phase=preflight_relief"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' || fail "preflight_relief failed"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
W=$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].metadata.name}')
REQ=$(kubectl describe node "$W" | awk '/memory/{if(seen++){print; exit}}' | head -1 || true)
kubectl describe node "$W" | sed -n '/Allocated resources:/,/Events:/p'
MEM_REQ_MI=$(kubectl describe node "$W" | awk '/Allocated resources:/,/Events:/{if($1=="memory"){gsub(/Mi/,"",$2); print $2; exit}}')
echo "worker_mem_requests_mi=${MEM_REQ_MI:-unknown}"
# require under 8Gi requested so a 4Gi sandbox can schedule
python3 - <<PY
import os,sys
m=os.environ.get("MEM","")
PY
# soft check via kubectl json
python3 - <<'PY'
import json,subprocess,sys
out=subprocess.check_output(["kubectl","get","node","-l","!node-role.kubernetes.io/control-plane","-o","json"])
node=json.loads(out)["items"][0]
alloc=node["status"]["allocatable"]["memory"]
# parse Ki
def tok(s):
  s=s.strip()
  if s.endswith("Ki"): return int(s[:-2])*1024
  if s.endswith("Mi"): return int(s[:-2])*1024*1024
  if s.endswith("Gi"): return int(s[:-2])*1024*1024*1024
  return int(s)
alloc_b=tok(alloc)
# sum requests
pods=json.loads(subprocess.check_output(["kubectl","get","pods","-A","--field-selector",f"spec.nodeName={node['metadata']['name']}","-o","json"]))
req=0
for p in pods["items"]:
  if p["status"].get("phase") in ("Succeeded","Failed"): continue
  for c in p["spec"].get("containers",[]):
    r=c.get("resources",{}).get("requests",{}).get("memory","0")
    req += tok(r) if r!="0" else 0
free=alloc_b-req
print(f"allocatable_b={alloc_b} requested_b={req} free_b={free} free_gi={free/1024/1024/1024:.2f}")
assert free >= 4*1024*1024*1024, f"need >=4Gi free, got {free}"
print("MEMORY_OK")
PY
W_IP=$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
COUNT=$(ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@$W_IP \
  "ctr -n k8s.io images ls 2>/dev/null | grep -c 6103c724 || true")
echo "image_count=$COUNT"
[[ "${COUNT:-0}" -ge 1 ]] || exit 1
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
curl -fsS http://127.0.0.1:8080/health
echo
echo PREFLIGHT_OK
REMOTE

# --- Matrix: Agent Sandbox ---
AS_STAMP=$(date -u +%Y%m%dT%H%M%SZ)
AS_OUT="results/scenario_a_as_validation_${AS_STAMP}"
AS_PRESERVE="$PRESERVE/matrix_agent_sandbox_${AS_STAMP}"
mkdir -p "$AS_PRESERVE"
say "phase=matrix_agent_sandbox out=$AS_OUT preserve=$AS_PRESERVE"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/matrix_agent_sandbox_retry.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:/root/.local/bin:\$PATH"
export PYTHONPATH=/root/Agent_Sandbox
export GIT_SHA=$GIT_SHA
export STRATUM_HOST_CLASS=vm
export STOP_ON_FAIL=1
export REQUIRE_TRACE=1
export REQUIRE_PRESERVE=1
export APPROVE_REPEATS=0
export PLATFORMS="agent_sandbox"
export MODES="reference idle"
export CONFIG=/root/Agent_Sandbox/$CONFIG
export OUT_ROOT=/root/Agent_Sandbox/$AS_OUT
export PRESERVE_DIR=/root/preserve/matrix_agent_sandbox_${AS_STAMP}
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
mkdir -p "\$OUT_ROOT" "\$PRESERVE_DIR"
cd /root/Agent_Sandbox
hash -r
which python3
python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
REMOTE
mkdir -p "$AS_PRESERVE"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/matrix_agent_sandbox_${AS_STAMP}/" "$AS_PRESERVE/" \
  2>&1 | tee -a "$EVID/rsync_preserve_as_retry.log" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$AS_OUT/" "$AS_PRESERVE/out/" \
  2>&1 | tee -a "$EVID/rsync_preserve_as_retry.log" || fail "rsync AS OUT failed"
python3 - <<PY || fail "Agent Sandbox matrix not all PASS"
import json
from pathlib import Path
root=Path("$AS_PRESERVE/out")
accs=list(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
assert len(accs)>=2, accs
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
  assert d.get("verdict")=="PASS", d
print("AS_OK")
PY
say "phase=matrix_agent_sandbox_ok"

# --- OpenSandbox Batch smoke ---
say "phase=opensandbox_batch_smoke"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/opensandbox_batch_smoke_retry.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:$PATH"
export PYTHONPATH=/root/Agent_Sandbox
export OPEN_SANDBOX_API_KEY=$(cat /root/opensandbox-api-key.txt)
export OPEN_SANDBOX_DOMAIN=localhost:8080
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
python3 - <<'PY'
from opensandbox.sync.sandbox import SandboxSync
from opensandbox.config.connection_sync import ConnectionConfigSync
from datetime import timedelta
import os
cfg=ConnectionConfigSync(
  domain=os.environ["OPEN_SANDBOX_DOMAIN"],
  api_key=os.environ["OPEN_SANDBOX_API_KEY"],
  protocol="http",
  request_timeout=timedelta(seconds=60),
)
sb=SandboxSync.create(
  "ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b",
  timeout=None,
  ready_timeout=timedelta(seconds=300),
  env={"SWEPERF_DISABLE_INTERNAL_SLEEP":"1"},
  resource={"cpu":"1","memory":"1Gi"},
  entrypoint=["python3","-c","import time; time.sleep(3600)"],
  connection_config=cfg,
)
print("sandbox_id", sb.id)
sb.destroy()
print("smoke_ok")
PY
REMOTE
say "phase=opensandbox_batch_smoke_ok"

# --- Matrix: OpenSandbox Batch ---
OS_STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OS_OUT="results/scenario_a_os_batch_validation_${OS_STAMP}"
OS_PRESERVE="$PRESERVE/matrix_opensandbox_batch_${OS_STAMP}"
mkdir -p "$OS_PRESERVE"
say "phase=matrix_opensandbox_batch out=$OS_OUT preserve=$OS_PRESERVE"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/matrix_opensandbox_batch_retry.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:/root/.local/bin:\$PATH"
export PYTHONPATH=/root/Agent_Sandbox
export GIT_SHA=$GIT_SHA
export STRATUM_HOST_CLASS=vm
export STOP_ON_FAIL=1
export REQUIRE_TRACE=1
export REQUIRE_PRESERVE=1
export APPROVE_REPEATS=0
export PLATFORMS="opensandbox_batch"
export MODES="reference idle"
export CONFIG=/root/Agent_Sandbox/$CONFIG
export OUT_ROOT=/root/Agent_Sandbox/$OS_OUT
export PRESERVE_DIR=/root/preserve/matrix_opensandbox_batch_${OS_STAMP}
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
mkdir -p "\$OUT_ROOT" "\$PRESERVE_DIR"
cd /root/Agent_Sandbox
which python3
python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
REMOTE
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/matrix_opensandbox_batch_${OS_STAMP}/" "$OS_PRESERVE/" \
  2>&1 | tee -a "$EVID/rsync_preserve_os_retry.log" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OS_OUT/" "$OS_PRESERVE/out/" \
  2>&1 | tee -a "$EVID/rsync_preserve_os_retry.log" || fail "rsync OS OUT failed"
python3 - <<PY || fail "OpenSandbox Batch matrix not all PASS"
import json
from pathlib import Path
root=Path("$OS_PRESERVE/out")
accs=list(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
assert len(accs)>=2, accs
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
  assert d.get("verdict")=="PASS", d
print("OS_BATCH_OK")
PY
say "phase=matrix_opensandbox_batch_ok"

{
  echo "status=PASS"
  echo "git_sha=$GIT_SHA"
  echo "job=$JOB_ID"
  echo "preserve=$PRESERVE"
  echo "as_preserve=$AS_PRESERVE"
  echo "os_preserve=$OS_PRESERVE"
  echo "at=$(date -Is)"
  echo "platforms=agent_sandbox,opensandbox_batch"
  echo "approve_repeats=0"
  echo "retry=memory_relief"
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
