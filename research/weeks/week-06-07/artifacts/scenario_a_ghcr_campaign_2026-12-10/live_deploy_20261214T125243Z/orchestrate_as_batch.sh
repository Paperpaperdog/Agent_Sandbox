#!/usr/bin/env bash
# Live VM-stratum validation: Agent Sandbox + OpenSandbox Batch on tip 2b5ec12.
# Waits for EnOSlib deploy, then: rsync → Python 3.14 suite → AS install → Batch
# install → smokes → separate matrix campaigns with durable preserve.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=2b5ec12ab2322cae7fec5267198517cb610af7d6
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
JOB_ID=${JOB_ID:-$(cat /tmp/scenario_a_oar_job.txt 2>/dev/null || true)}
JOB_ID=${JOB_ID:?JOB_ID or /tmp/scenario_a_oar_job.txt required}
DEPLOY_PID_FILE=${DEPLOY_PID_FILE:-/tmp/scenario_a_enoslib_deploy.pid}
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml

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

say "phase=start git_sha=$GIT_SHA job=$JOB_ID platforms=agent_sandbox,opensandbox_batch"

# --- Wait for EnOSlib deploy ---
say "phase=wait_enoslib_deploy"
for i in $(seq 1 2000); do
  st=$(oarstat -j "$JOB_ID" -f 2>/dev/null | awk -F'= ' '/^[[:space:]]*state =/{print $2; exit}' || echo MISSING)
  if [[ -f "$EVID/deploy.exit" ]]; then
    dex=$(cat "$EVID/deploy.exit")
    say "deploy.exit=$dex oar_state=$st poll=$i"
    [[ "$dex" == "0" ]] || fail "enoslib deploy exited $dex"
    break
  fi
  dep_pid=$(cat "$DEPLOY_PID_FILE" 2>/dev/null || true)
  if [[ -n "${dep_pid:-}" ]] && ! kill -0 "$dep_pid" 2>/dev/null; then
    sleep 5
    if [[ -f "$EVID/deploy.exit" ]]; then
      continue
    fi
    fail "enoslib deploy pid $dep_pid died without writing deploy.exit (oar=$st)"
  fi
  if (( i % 10 == 1 )); then
    say "waiting_deploy poll=$i oar_state=$st"
  fi
  if [[ "$st" == "Error" || "$st" == "Terminated" ]]; then
    sleep 15
    if [[ -f "$EVID/deploy.exit" ]]; then
      continue
    fi
    fail "OAR job $JOB_ID entered $st before deploy.exit"
  fi
  sleep 30
done
[[ -f "$EVID/deploy.exit" ]] || fail "timed out waiting for deploy.exit"
[[ "$(cat "$EVID/deploy.exit")" == "0" ]] || fail "deploy failed"

[[ -f "$KEY" ]] || fail "ephemeral key missing: $KEY"
[[ -f "$DEPLOY_DIR/cp_node_list" ]] || fail "cp_node_list missing"
[[ -f "$DEPLOY_DIR/all_node_list" ]] || fail "all_node_list missing"
CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
W=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/all_node_list")
while read -r h; do
  [[ -n "$h" && "$h" != "$CP" ]] && W=$h && break
done < "$DEPLOY_DIR/all_node_list"
say "phase=nodes CP=$CP W=$W"
{
  echo "CP=$CP"
  echo "W=$W"
  echo "JOB=$JOB_ID"
  echo "GIT_SHA=$GIT_SHA"
} > "$EVID/nodes.txt"

"${SSH[@]}" "root@$CP" 'hostname; kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -o wide' \
  > "$EVID/kubectl_nodes.txt" 2>&1 || fail "kubectl nodes failed"
grep -q Ready "$EVID/kubectl_nodes.txt" || fail "no Ready nodes"

# --- Durable preserve probe ---
say "phase=preserve_probe"
mkdir -p "$PRESERVE/preflight_probe"
echo "probe $(date -Is) git=$GIT_SHA job=$JOB_ID" > "$PRESERVE/preflight_probe/ok.txt"
case "$PRESERVE" in
  /home/bjin/*) ;;
  *) fail "PRESERVE_DIR not under durable home: $PRESERVE" ;;
esac
say "phase=preserve_probe_ok path=$PRESERVE"

# --- Rsync tip WITH .git ---
say "phase=rsync_tip"
rsync -az --delete \
  --exclude 'artifacts/' \
  --exclude 'results/' \
  --exclude 'research/weeks/week-06-07/artifacts/' \
  --exclude 'deploy/cluster-enoslib/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib-day/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib/archive_*/' \
  --exclude 'deploy/cluster-enoslib-day/archive_*/' \
  --exclude '.venv-py314/' \
  --exclude '.venv/' \
  -e "$RSYNC_SSH" \
  /home/bjin/Agent_Sandbox/ "root@$CP:/root/Agent_Sandbox/" \
  2>&1 | tee "$EVID/rsync_agent_sandbox.log" | tail -30
"${SSH[@]}" "root@$CP" "git config --global --add safe.directory /root/Agent_Sandbox; TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD); echo TREE=\$TREE; test \"\$TREE\" = \"$GIT_SHA\"" \
  || fail "GIT_SHA mismatch after rsync"
say "phase=rsync_ok"

# --- CP Python 3.14 + locked deps + offline suite ---
say "phase=cp_python314_unittest"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/offline_unittest_cp.log"
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export PATH="/root/.local/bin:$PATH"
cd /root/Agent_Sandbox
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | UV_NO_MODIFY_PATH=1 sh
fi
export PATH="/root/.local/bin:$PATH"
uv python install 3.14
uv venv --python 3.14 /root/.venv-py314
mkdir -p /root/preserve
uv pip install --python /root/.venv-py314/bin/python -r benchmark/requirements.txt
/root/.venv-py314/bin/python --version | tee /root/preserve/python_version.txt
PYTHONPATH=/root/Agent_Sandbox /root/.venv-py314/bin/python -m unittest discover -s benchmark/tests -v
echo UNITTEST_EXIT=$?
REMOTE
grep -q '^OK$' "$EVID/offline_unittest_cp.log" || fail "CP offline unittest did not report OK"
say "phase=cp_unittest_ok"

# --- Preflight: SSH, cgroup v2, image ---
say "phase=preflight"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/preflight.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl get nodes -o wide
W_IP=\$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
echo W_IP=\$W_IP
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@\$W_IP 'hostname; mount | grep -E cgroup2 || true; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || ls /sys/fs/cgroup | head'
# Pull pinned image (containerd)
if command -v crictl >/dev/null 2>&1; then
  crictl pull '$IMAGE' || true
elif command -v ctr >/dev/null 2>&1; then
  ctr -n k8s.io images pull '$IMAGE' || true
fi
crictl images 2>/dev/null | grep -E '6103c724|sweperf' || ctr -n k8s.io images ls 2>/dev/null | grep -E '6103c724|sweperf' || echo IMAGE_PULL_CHECK_MANUAL
kubectl version -o yaml | head -40
REMOTE
say "phase=preflight_done"

# --- Deploy Agent Sandbox ---
say "phase=agent_sandbox_install"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/agent_sandbox_install.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
bash /root/Agent_Sandbox/deploy/agent-sandbox/install.sh
kubectl get ns benchmark >/dev/null 2>&1 || kubectl create namespace benchmark
kubectl get pods -n agent-sandbox-system
kubectl get crd | grep -i sandbox || true
REMOTE
say "phase=agent_sandbox_install_ok"

# --- Deploy OpenSandbox Batch ---
say "phase=opensandbox_batch_install"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/opensandbox_batch_install.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export DEBIAN_FRONTEND=noninteractive
# helm if missing
if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi
# Install Batch; capture API key
API_KEY=$(openssl rand -hex 32)
export OPEN_SANDBOX_API_KEY="$API_KEY"
bash /root/Agent_Sandbox/deploy/opensandbox/install-batch.sh
echo "$API_KEY" > /root/opensandbox-api-key.txt
chmod 600 /root/opensandbox-api-key.txt
# Persist into runtime.env on CP
mkdir -p /root/Agent_Sandbox/benchmark/configs
cat > /root/Agent_Sandbox/benchmark/configs/runtime.env <<EOF
OPEN_SANDBOX_API_KEY=$API_KEY
OPEN_SANDBOX_DOMAIN=localhost:8080
OPENSANDBOX_FAST_TEMPLATE_ID=
KUBECONFIG=/etc/kubernetes/admin.conf
GIT_SHA=2b5ec12ab2322cae7fec5267198517cb610af7d6
EOF
chmod 600 /root/Agent_Sandbox/benchmark/configs/runtime.env
# Port-forward server for SDK domain localhost:8080
pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
nohup kubectl --kubeconfig=/etc/kubernetes/admin.conf -n opensandbox-system \
  port-forward svc/opensandbox-server 8080:80 \
  >/root/preserve/opensandbox-port-forward.log 2>&1 &
echo $! > /root/preserve/opensandbox-port-forward.pid
sleep 3
curl -fsS http://127.0.0.1:8080/health || curl -fsS http://127.0.0.1:8080/ || true
kubectl get pods -n opensandbox-system
kubectl get crd | grep -iE 'batchsandbox|opensandbox' || true
REMOTE
# Copy API key locally without committing (redacted log note only)
say "phase=opensandbox_batch_install_ok"

# --- Agent Sandbox smoke ---
say "phase=agent_sandbox_smoke"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/agent_sandbox_smoke.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl apply -f /root/Agent_Sandbox/deploy/agent-sandbox/examples/hello-sandbox.yaml
for i in $(seq 1 60); do
  phase=$(kubectl get sandbox hello -n agent-sandbox-demo -o jsonpath='{.status.phase}' 2>/dev/null || echo "")
  echo "hello_phase=$phase poll=$i"
  [[ "$phase" == "Ready" || "$phase" == "Running" ]] && break
  sleep 5
done
POD=$(kubectl get pods -n agent-sandbox-demo -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
echo POD=$POD
[[ -n "$POD" ]] || exit 1
kubectl exec -n agent-sandbox-demo "$POD" -- echo smoke_ok
kubectl delete sandbox hello -n agent-sandbox-demo --wait=true
REMOTE
say "phase=agent_sandbox_smoke_ok"

# --- Matrix: Agent Sandbox reference+idle ---
AS_STAMP=$(date -u +%Y%m%dT%H%M%SZ)
AS_OUT="results/scenario_a_as_validation_${AS_STAMP}"
AS_PRESERVE="$PRESERVE/matrix_agent_sandbox_${AS_STAMP}"
mkdir -p "$AS_PRESERVE"
say "phase=matrix_agent_sandbox out=$AS_OUT preserve=$AS_PRESERVE"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/matrix_agent_sandbox.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.local/bin:/root/.venv-py314/bin:\$PATH"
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
# Prefer pinned interpreter for matrix python snippets
export PATH="/root/.venv-py314/bin:\$PATH"
hash -r
which python3
python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
REMOTE
# Pull AS matrix artifacts to durable preserve
mkdir -p "$AS_PRESERVE"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/matrix_agent_sandbox_${AS_STAMP}/" "$AS_PRESERVE/" \
  2>&1 | tee -a "$EVID/rsync_preserve_as.log" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$AS_OUT/" "$AS_PRESERVE/out/" \
  2>&1 | tee -a "$EVID/rsync_preserve_as.log" || fail "rsync AS OUT failed"
# Require PASS verdicts
python3 - <<PY || fail "Agent Sandbox matrix not all PASS"
import json,sys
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

# --- OpenSandbox Batch smoke (SDK create/destroy) ---
say "phase=opensandbox_batch_smoke"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/opensandbox_batch_smoke.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:$PATH"
export PYTHONPATH=/root/Agent_Sandbox
export OPEN_SANDBOX_API_KEY=$(cat /root/opensandbox-api-key.txt)
export OPEN_SANDBOX_DOMAIN=localhost:8080
# Ensure port-forward alive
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

# --- Matrix: OpenSandbox Batch reference+idle ---
OS_STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OS_OUT="results/scenario_a_os_batch_validation_${OS_STAMP}"
OS_PRESERVE="$PRESERVE/matrix_opensandbox_batch_${OS_STAMP}"
mkdir -p "$OS_PRESERVE"
say "phase=matrix_opensandbox_batch out=$OS_OUT preserve=$OS_PRESERVE"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/matrix_opensandbox_batch.console.log"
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
# Ensure port-forward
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
  2>&1 | tee -a "$EVID/rsync_preserve_os.log" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OS_OUT/" "$OS_PRESERVE/out/" \
  2>&1 | tee -a "$EVID/rsync_preserve_os.log" || fail "rsync OS OUT failed"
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

# --- Final status ---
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
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
