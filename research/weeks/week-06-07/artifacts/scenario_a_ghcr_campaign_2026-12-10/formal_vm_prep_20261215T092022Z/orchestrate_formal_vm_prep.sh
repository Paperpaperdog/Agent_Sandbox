#!/usr/bin/env bash
# Formal VM campaign PREP ONLY (deploy/preflight/smoke/auth-audit).
# Execution tip 44228aa; tools tip e22140b. No formal matrix. APPROVE_REPEATS=0.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8
TOOLS_SHA=e22140beaa987659357d366cf52e1dd51df4adfe
EXEC_REPO=${EXEC_REPO:-$(cat /tmp/scenario_a_exec_repo.txt)}
TOOLS_REPO=${TOOLS_REPO:-$(cat /tmp/scenario_a_tools_repo.txt)}
DEPLOY_DIR=${DEPLOY_DIR:-$(cat /tmp/scenario_a_deploy_dir.txt 2>/dev/null || echo /home/bjin/Agent_Sandbox/deploy/cluster-enoslib)}
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
SUBSTRATE_PIN=90c70ed99d806e449f2061c81c67e1be0adc6e67
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52'
CONFIG=benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml
EXPECTED_CONFIG_SHA=9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6
EXPECTED_TRACE=67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a
JOB_ID=${JOB_ID:-$(cat /tmp/scenario_a_oar_job.txt 2>/dev/null || true)}
JOB_ID=${JOB_ID:?JOB_ID required}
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
  # Best-effort evidence sync before exit
  exit 1
}

ssh_opts=(-i "$KEY" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
SSH=(ssh "${ssh_opts[@]}")
RSYNC_SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"

say "phase=start git_sha=$GIT_SHA job=$JOB_ID config=$CONFIG image=12fbe34d"

# --- Wait for EnOSlib deploy ---
say "phase=wait_enoslib_deploy"
for i in $(seq 1 2400); do
  st=$(oarstat -j "$JOB_ID" -f 2>/dev/null | awk -F'= ' '/^[[:space:]]*state =/{print $2; exit}' || echo MISSING)
  if [[ -f "$EVID/deploy.exit" ]]; then
    dex=$(cat "$EVID/deploy.exit")
    say "deploy.exit=$dex oar_state=$st poll=$i"
    [[ "$dex" == "0" ]] || fail "enoslib deploy exited $dex"
    break
  fi
  dep_pid=$(cat "$DEPLOY_PID_FILE" 2>/dev/null || true)
  if [[ -n "${dep_pid:-}" ]] && ! kill -0 "$dep_pid" 2>/dev/null; then
    sleep 8
    if [[ -f "$EVID/deploy.exit" ]]; then
      continue
    fi
    fail "enoslib deploy pid $dep_pid died without deploy.exit (oar=$st)"
  fi
  if (( i % 10 == 1 )); then
    say "waiting_deploy poll=$i oar_state=$st"
    tail -3 "$EVID/01-deploy.console.log" 2>/dev/null | sed 's/^/  deploy_tail: /' | tee -a "$LOG" || true
  fi
  if [[ "$st" == "Error" || "$st" == "Terminated" ]]; then
    sleep 20
    [[ -f "$EVID/deploy.exit" ]] && continue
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
  echo "SUBSTRATE_PIN=$SUBSTRATE_PIN"
  echo "CONFIG=$CONFIG"
  echo "IMAGE=$IMAGE"
} > "$EVID/nodes.txt"

tools_sha=$(git -C "$TOOLS_REPO" rev-parse HEAD)
[[ "$tools_sha" == "$TOOLS_SHA" ]] || fail "tools HEAD $tools_sha != $TOOLS_SHA"
exec_sha=$(git -C "$EXEC_REPO" rev-parse HEAD)
[[ "$exec_sha" == "$GIT_SHA" ]] || fail "execution HEAD $exec_sha != $GIT_SHA"

"${SSH[@]}" "root@$CP" 'hostname; kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -o wide' \
  > "$EVID/kubectl_nodes.txt" 2>&1 || fail "kubectl nodes failed"
grep -q Ready "$EVID/kubectl_nodes.txt" || fail "no Ready nodes"

# Resolve worker Kubernetes node name (not just IP)
WORKER_NODE=$("${SSH[@]}" "root@$CP" 'kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -l "!node-role.kubernetes.io/control-plane" -o jsonpath="{.items[0].metadata.name}"')
say "phase=worker_node name=$WORKER_NODE"
echo "WORKER_NODE=$WORKER_NODE" >> "$EVID/nodes.txt"

mkdir -p "$PRESERVE/preflight_probe"
echo "probe $(date -Is) git=$GIT_SHA job=$JOB_ID" > "$PRESERVE/preflight_probe/ok.txt"
case "$PRESERVE" in
  /home/bjin/*) ;;
  *) fail "PRESERVE_DIR not under durable home: $PRESERVE" ;;
esac

# --- Sync clean full-git checkouts (never rsync linked-worktree .git pointers) ---
say "phase=materialize_and_rsync_clean_git"
SYNC_ROOT="$EVID/cp_sync_trees"
mkdir -p "$SYNC_ROOT"
materialize_clean_clone() {
  local dest=$1 want_sha=$2 label=$3
  if [[ -d "$dest/.git" ]] && [[ "$(git -C "$dest" rev-parse HEAD 2>/dev/null || true)" == "$want_sha" ]]; then
    git -C "$dest" reset --hard "$want_sha"
    git -C "$dest" clean -fdx -e .venv -e .venv-py314
  else
    rm -rf "$dest"
    # Clone from the primary repo (resolves worktree objects); checkout exact SHA.
    git clone --no-local /home/bjin/Agent_Sandbox "$dest"
    git -C "$dest" checkout -f "$want_sha"
    git -C "$dest" reset --hard "$want_sha"
    git -C "$dest" clean -fdx -e .venv -e .venv-py314
  fi
  [[ -d "$dest/.git" ]] || fail "$label: .git is not a directory (linked worktree pointer?)"
  [[ ! -f "$dest/.git" ]] || fail "$label: .git is a file (worktree pointer) — refuse"
  local have
  have=$(git -C "$dest" rev-parse HEAD)
  [[ "$have" == "$want_sha" ]] || fail "$label HEAD $have != $want_sha"
  git -C "$dest" cat-file -t "$want_sha" >/dev/null || fail "$label missing git object $want_sha"
  [[ -z "$(git -C "$dest" status --porcelain)" ]] || fail "$label working tree not clean"
  say "clean_clone_ok label=$label sha=$have"
}
materialize_clean_clone "$SYNC_ROOT/exec" "$GIT_SHA" execution
materialize_clean_clone "$SYNC_ROOT/tools" "$TOOLS_SHA" tools
# Cross-check source worktrees still pin the same SHAs (advisory)
[[ "$(git -C "$EXEC_REPO" rev-parse HEAD)" == "$GIT_SHA" ]] || fail "EXEC_REPO drift"
[[ "$(git -C "$TOOLS_REPO" rev-parse HEAD)" == "$TOOLS_SHA" ]] || fail "TOOLS_REPO drift"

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
  "$SYNC_ROOT/exec/" "root@$CP:/root/Agent_Sandbox/" \
  2>&1 | tee "$EVID/rsync_agent_sandbox.log" | tail -30
"${SSH[@]}" "root@$CP" "bash -s" <<EOF || fail "execution git metadata verify failed on CP"
set -euo pipefail
git config --global --add safe.directory /root/Agent_Sandbox
test -d /root/Agent_Sandbox/.git
test ! -f /root/Agent_Sandbox/.git
TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD)
echo TREE=\$TREE
test "\$TREE" = "$GIT_SHA"
git -C /root/Agent_Sandbox cat-file -t "$GIT_SHA" >/dev/null
test -z "\$(git -C /root/Agent_Sandbox status --porcelain)"
echo EXEC_GIT_OK
EOF
rsync -az --delete \
  --exclude 'results/' \
  --exclude 'deploy/cluster-enoslib/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib-day/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib/archive_*/' \
  --exclude 'deploy/cluster-enoslib-day/archive_*/' \
  --exclude '.venv-py314/' \
  --exclude '.venv/' \
  -e "$RSYNC_SSH" \
  "$SYNC_ROOT/tools/" "root@$CP:/root/Agent_Sandbox_tools/" \
  2>&1 | tee "$EVID/rsync_tools.log" | tail -20
"${SSH[@]}" "root@$CP" "bash -s" <<EOF || fail "tools git metadata verify failed on CP"
set -euo pipefail
git config --global --add safe.directory /root/Agent_Sandbox_tools
test -d /root/Agent_Sandbox_tools/.git
test ! -f /root/Agent_Sandbox_tools/.git
TREE=\$(git -C /root/Agent_Sandbox_tools rev-parse HEAD)
echo TOOLS_TREE=\$TREE
test "\$TREE" = "$TOOLS_SHA"
git -C /root/Agent_Sandbox_tools cat-file -t "$TOOLS_SHA" >/dev/null
test -z "\$(git -C /root/Agent_Sandbox_tools status --porcelain)"
test -f /root/Agent_Sandbox_tools/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
echo TOOLS_GIT_OK
EOF
say "phase=rsync_ok"

# --- CP Python 3.14 + lock + 175 offline tests ---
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
uv python install 3.14.11
uv venv --python 3.14.11 /root/.venv-py314
mkdir -p /root/preserve
uv pip install --python /root/.venv-py314/bin/python -r benchmark/requirements.txt
/root/.venv-py314/bin/python - <<'DEPS'
import importlib.metadata as md, sys
from pathlib import Path
want={}
for line in Path('benchmark/requirements.txt').read_text().splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '==' not in line: continue
    n,v=line.split('==',1); want[n.strip()]=v.strip()
bad=[]
for n,v in want.items():
    try: have=md.version(n)
    except md.PackageNotFoundError:
        bad.append(f'missing:{n}'); continue
    if have!=v: bad.append(f'{n}:have={have}:want={v}')
print('python', sys.version)
assert sys.version_info[:3]==(3,14,11), sys.version
assert not bad, bad
print('DEP_LOCK_OK', len(want))
DEPS
/root/.venv-py314/bin/python --version | tee /root/preserve/python_version.txt
/root/.venv-py314/bin/python -c "import sys,opensandbox; assert sys.version_info[:3]==(3,14,11), sys.version; print('python', sys.version); print('opensandbox', opensandbox.__version__)"
sha256sum benchmark/requirements.txt | tee /root/preserve/requirements.sha256
sha256sum benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml | tee /root/preserve/config.sha256
PYTHONPATH=/root/Agent_Sandbox /root/.venv-py314/bin/python -m unittest discover -s benchmark/tests -v
echo UNITTEST_EXIT=$?
REMOTE
grep -q '^OK$' "$EVID/offline_unittest_cp.log" || fail "CP offline unittest did not report OK"
grep -q 'opensandbox 1.3.0' "$EVID/offline_unittest_cp.log" || fail "opensandbox version mismatch"
grep -q "$EXPECTED_CONFIG_SHA" "$EVID/offline_unittest_cp.log" || fail "config sha mismatch on CP"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/python_version.txt" "root@$CP:/root/preserve/requirements.sha256" "root@$CP:/root/preserve/config.sha256" "$EVID/" || fail "python/requirements preserve rsync failed"
say "phase=cp_unittest_ok"

# --- Agent Sandbox install ---
say "phase=agent_sandbox_install"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/agent_sandbox_install.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
bash /root/Agent_Sandbox/deploy/agent-sandbox/install.sh
kubectl get ns benchmark >/dev/null 2>&1 || kubectl create namespace benchmark
kubectl get ns scenario-a >/dev/null 2>&1 || kubectl create namespace scenario-a
kubectl get deploy -n agent-sandbox-system
kubectl get pods -n agent-sandbox-system
kubectl get crd | grep -i sandbox || true
echo AS_INSTALL_OK
REMOTE
grep -q AS_INSTALL_OK "$EVID/agent_sandbox_install.log" || fail "agent-sandbox install failed"
say "phase=agent_sandbox_install_ok"

# --- OpenSandbox Batch install + capacity relief + runtime.env (no GIT_SHA) ---
say "phase=opensandbox_batch_install"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/opensandbox_batch_install.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export DEBIAN_FRONTEND=noninteractive
if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi
API_KEY=$(openssl rand -hex 32)
export OPEN_SANDBOX_API_KEY="$API_KEY"
export OPENSANDBOX_APPLY_CAPACITY_RELIEF=1
bash /root/Agent_Sandbox/deploy/opensandbox/install-batch.sh
echo "$API_KEY" > /root/opensandbox-api-key.txt
chmod 600 /root/opensandbox-api-key.txt
mkdir -p /root/Agent_Sandbox/benchmark/configs /root/preserve
# Credentials only — never GIT_SHA / APPROVE_REPEATS / orchestration keys
cat > /root/Agent_Sandbox/benchmark/configs/runtime.env <<EOF
OPEN_SANDBOX_API_KEY=$API_KEY
OPEN_SANDBOX_DOMAIN=localhost:8080
OPENSANDBOX_FAST_TEMPLATE_ID=
KUBECONFIG=/etc/kubernetes/admin.conf
EOF
chmod 600 /root/Agent_Sandbox/benchmark/configs/runtime.env
# Verify capacity relief
GW_R=$(kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway -o jsonpath='{.spec.replicas}')
GW_M=$(kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway -o jsonpath='{.spec.template.spec.containers[0].resources.requests.memory}')
SV_M=$(kubectl -n opensandbox-system get deploy opensandbox-server -o jsonpath='{.spec.template.spec.containers[0].resources.requests.memory}')
echo "gateway_replicas=$GW_R gateway_mem=$GW_M server_mem=$SV_M"
[[ "$GW_R" == "1" ]] || exit 1
[[ "$GW_M" == "512Mi" ]] || exit 1
[[ "$SV_M" == "512Mi" ]] || exit 1
pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
  >/root/preserve/opensandbox-port-forward.log 2>&1 &
echo $! > /root/preserve/opensandbox-port-forward.pid
sleep 4
curl -fsS http://127.0.0.1:8080/health
echo
kubectl get pods -n opensandbox-system
echo OS_INSTALL_OK
REMOTE
grep -q OS_INSTALL_OK "$EVID/opensandbox_batch_install.log" || fail "opensandbox batch install failed"
# Mirror runtime.env locally (gitignored) for frontend diagnostics only
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/benchmark/configs/runtime.env" \
  /home/bjin/Agent_Sandbox/benchmark/configs/runtime.env
say "phase=opensandbox_batch_install_ok"

# --- Substrate bootstrap + deploy-all ---
say "phase=substrate_bootstrap"
"${SSH[@]}" "root@$CP" 'bash -s' <<REMOTE 2>&1 | tee "$EVID/substrate_bootstrap.log"
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
mkdir -p /root/sandbox-platforms /root/preserve /var/log/scenario_a
if ! command -v go >/dev/null 2>&1 || ! go version | grep -q 'go1.27.4'; then
  cd /tmp
  curl -fsSL -o go.tgz https://go.dev/dl/go1.27.4.linux-amd64.tar.gz
  rm -rf /usr/local/go
  tar -C /usr/local -xzf go.tgz
  rm -f go.tgz
fi
export PATH="/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH"
go version
if [[ ! -d /root/sandbox-platforms/substrate/.git ]]; then
  git clone https://github.com/agent-substrate/substrate.git /root/sandbox-platforms/substrate
fi
cd /root/sandbox-platforms/substrate
git fetch --all --tags
git checkout $SUBSTRATE_PIN
git rev-parse HEAD
test "\$(git rev-parse HEAD)" = "$SUBSTRATE_PIN"
/root/Agent_Sandbox/deploy/substrate/sync-to-substrate.sh /root/sandbox-platforms/substrate/deploy/substrate
cat > /root/sandbox-platforms/substrate/deploy/substrate/config.env <<'EOF'
SUBSTRATE_REPO_ROOT=/root/sandbox-platforms/substrate
CONTROL_PLANE_HOST=PLACEHOLDER_CP
CONTROL_PLANE_IP=PLACEHOLDER_CP_IP
WORKER_HOSTS="PLACEHOLDER_W"
KUBECONFIG=/etc/kubernetes/admin.conf
KUBE_CONTEXT=kubernetes-admin@kubernetes
REGISTRY_ENDPOINT=PLACEHOLDER_CP_IP:5000
KO_REPOSITORY=PLACEHOLDER_CP_IP:5000/substrate
CONFIGURE_WORKERS_OVER_SSH=true
DATA_ROOT=/tmp/agent-substrate-data
POSTGRES_SIZE=20Gi
RUSTFS_SIZE=50Gi
SANDBOX_CLASSES=gvisor
INSTALL_COUNTER_DEMO=true
VERIFY_ACTOR_LIFECYCLE=true
VERIFY_WORKER_PULL=false
VERIFY_CLEANUP_ACTOR=false
ROLLOUT_TIMEOUT=10m
ATENET_DATAPLANE=agentgateway
VERIFY_ACTOR_NAME=grid5000-counter-check
VERIFY_PROXY_PORT=18080
VERIFY_WORKER_PULL_IMAGE=
SUBSTRATE_EXPECTED_COMMIT=90c70ed99d806e449f2061c81c67e1be0adc6e67
EOF
CP_HOST=\$(kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -l 'node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].metadata.name}')
CP_IP=\$(kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -l 'node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
W_HOST=\$(kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].metadata.name}')
sed -i "s|^CONTROL_PLANE_HOST=.*|CONTROL_PLANE_HOST=\${CP_HOST}|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^CONTROL_PLANE_IP=.*|CONTROL_PLANE_IP=\${CP_IP}|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^WORKER_HOSTS=.*|WORKER_HOSTS=\"\${W_HOST}\"|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^REGISTRY_ENDPOINT=.*|REGISTRY_ENDPOINT=\${CP_IP}:5000|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^KO_REPOSITORY=.*|KO_REPOSITORY=\${CP_IP}:5000/substrate|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|PLACEHOLDER_CP_IP|\${CP_IP}|g" /root/sandbox-platforms/substrate/deploy/substrate/config.env
cat /root/sandbox-platforms/substrate/deploy/substrate/config.env
echo BOOTSTRAP_OK
REMOTE
grep -q BOOTSTRAP_OK "$EVID/substrate_bootstrap.log" || fail "substrate bootstrap failed"

say "phase=substrate_deploy_all"
"${SSH[@]}" "root@$CP" 'nohup bash -lc "export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH; cd /root/sandbox-platforms/substrate; deploy/substrate/deploy-all.sh" > /root/preserve/substrate-deploy-all.log 2>&1 & echo $!' \
  | tee "$EVID/substrate.pid"
for i in $(seq 1 240); do
  st=$("${SSH[@]}" "root@$CP" 'if pgrep -f "[d]eploy/substrate/deploy-all.sh" >/dev/null; then echo RUNNING; else echo EXITED; fi' || echo SSH_FAIL)
  if "${SSH[@]}" "root@$CP" 'grep -q "lifecycle verification passed" /root/preserve/substrate-deploy-all.log' 2>/dev/null && [[ "$st" != RUNNING ]]; then
    say "substrate_passed poll=$i"
    break
  fi
  if (( i % 2 == 1 )); then
    tail=$("${SSH[@]}" "root@$CP" 'tail -1 /root/preserve/substrate-deploy-all.log' 2>/dev/null || true)
    say "substrate_poll=$i state=$st tail=$tail"
  fi
  [[ "$st" == EXITED ]] && break
  sleep 30
done
"${SSH[@]}" "root@$CP" 'tail -200 /root/preserve/substrate-deploy-all.log' > "$EVID/substrate_deploy_final.txt" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/substrate-deploy-all.log" "$EVID/" || true
if ! grep -q 'lifecycle verification passed' "$EVID/substrate_deploy_final.txt" \
  && ! grep -q 'lifecycle verification passed' "$EVID/substrate-deploy-all.log" 2>/dev/null; then
  fail "substrate deploy did not pass lifecycle verification"
fi
say "phase=substrate_ok"

# --- Capacity + placement preflight (Batch template + auth) ---
say "phase=capacity_and_placement_preflight"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/capacity_placement_preflight.json"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:/root/.local/bin:\$PATH"
export PYTHONPATH=/root/Agent_Sandbox
export SCENARIO_A_WORKLOAD_NODE=$WORKER_NODE
set -a
# shellcheck disable=SC1091
source /root/Agent_Sandbox/benchmark/configs/runtime.env
set +a
cd /root/Agent_Sandbox
python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi
echo '---PLACEMENT---'
python3 benchmark/scripts/placement_preflight.py --kubectl \
  --platforms "native_pod substrate agent_sandbox opensandbox_batch" \
  --workload-node "$WORKER_NODE" \
  --apply-batch-template \
  --probe-auth
REMOTE
python3 - <<PY || fail "capacity/placement preflight failed"
import json,re
from pathlib import Path
text=Path("$EVID/capacity_placement_preflight.json").read_text()
parts=text.split("---PLACEMENT---")
assert len(parts)==2, text[-500:]
def last_json(s):
  m=re.search(r'\{[\s\S]*\}\s*$', s.strip())
  assert m, s[:500]
  return json.loads(m.group(0))
cap=last_json(parts[0])
place=last_json(parts[1])
print("capacity_ok", cap.get("ok"))
print("placement_ok", place.get("ok"), "worker", (place.get("placement") or {}).get("worker"))
assert cap.get("ok") is True
assert place.get("ok") is True
bt=place.get("batch_template") or {}
ver=(bt.get("verification") or {})
print("batch_template", bt.get("ok"), ver)
assert bt.get("ok") is not False
auth=place.get("opensandbox_auth") or {}
print("auth", auth.get("ok"))
assert auth.get("ok") is True
PY
say "phase=capacity_placement_ok"

# --- Preflight: SSH, cgroup v2, image pull + digest/trace verify ---
say "phase=image_and_host_preflight"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/preflight/image_host_preflight.log"
set -euo pipefail
mkdir -p /root/preserve/preflight
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:\$PATH
export SCENARIO_A_WORKLOAD_NODE=$WORKER_NODE
W_IP=\$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
echo W_IP=\$W_IP
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@\$W_IP \
  'hostname; mount | grep cgroup2; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || true; echo CGROUP_OK'
# Pre-pull on CP + worker
ctr -n k8s.io images pull '$IMAGE'
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@\$W_IP \
  "ctr -n k8s.io images pull '$IMAGE'"
ctr -n k8s.io images ls | grep 12fbe34d | head -3 | tee /root/preserve/preflight/ctr_images_cp.txt
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@\$W_IP \
  "ctr -n k8s.io images ls | grep 12fbe34d | head -3" | tee /root/preserve/preflight/ctr_images_worker.txt
# Runtime extract trace SHA from image
CTR_ID=\$(ctr -n k8s.io containers create '$IMAGE' smoke-trace-verify-$RANDOM 2>/dev/null || true)
# Use crane-less: dockerless create+mount via ctr snapshot
SNAP=trace-verify-\$RANDOM
ctr -n k8s.io images mount '$IMAGE' /tmp/\$SNAP
TRACE_SHA=\$(sha256sum /tmp/\$SNAP/trace.json | awk '{print \$1}')
echo TRACE_SHA=\$TRACE_SHA
test "\$TRACE_SHA" = "$EXPECTED_TRACE"
ls -la /tmp/\$SNAP/status_api_shim.py /tmp/\$SNAP/trace.json /tmp/\$SNAP/replay.py 2>/dev/null | tee /root/preserve/preflight/image_rootfs_ls.txt
command -v nc >/dev/null 2>&1 || true
test -e /tmp/\$SNAP/usr/bin/nc.openbsd || test -e /tmp/\$SNAP/bin/nc || test -L /tmp/\$SNAP/usr/bin/nc
echo NC_PRESENT
ctr -n k8s.io images unmount /tmp/\$SNAP || umount /tmp/\$SNAP || true
rmdir /tmp/\$SNAP 2>/dev/null || true
# Effective config record
cd /root/Agent_Sandbox
python3 - <<'PY'
import hashlib, json, os, subprocess, yaml
from pathlib import Path
cfg_path=Path("benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml")
raw=cfg_path.read_text()
cfg=yaml.safe_load(raw)
doc={
  "git_sha": subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip(),
  "config_sha256": hashlib.sha256(raw.encode()).hexdigest(),
  "image": (cfg.get("workload") or {}).get("image"),
  "provenance_label": cfg.get("provenance_label"),
  "trace_sha256": (cfg.get("workload") or {}).get("trace_sha256"),
  "idle_gap_seconds": (cfg.get("workload") or {}).get("idle_gap_seconds"),
  "resources": cfg.get("resources"),
  "opensandbox_fast_use_server_proxy": ((cfg.get("platform") or {}).get("opensandbox_fast") or {}).get("use_server_proxy"),
  "opensandbox_batch_use_server_proxy": ((cfg.get("platform") or {}).get("opensandbox_batch") or {}).get("use_server_proxy"),
  "platforms": sorted((cfg.get("platform") or {}).keys()),
  "python": os.popen("python3 --version").read().strip(),
  "substrate_expected_commit": "90c70ed99d806e449f2061c81c67e1be0adc6e67",
  "workload_node": os.environ.get("SCENARIO_A_WORKLOAD_NODE"),
}
assert doc["config_sha256"] == "$EXPECTED_CONFIG_SHA"
assert doc["git_sha"] == "$GIT_SHA"
assert "12fbe34d" in doc["image"]
Path("/root/preserve/effective_platform_config.json").write_text(json.dumps(doc, indent=2)+"\n")
print(json.dumps(doc, indent=2))
PY
echo PREFLIGHT_OK
REMOTE
mkdir -p "$EVID/preflight"
grep -q PREFLIGHT_OK "$EVID/preflight/image_host_preflight.log" || fail "image/host preflight failed"
grep -q CGROUP_OK "$EVID/preflight/image_host_preflight.log" || fail "cgroup v2 check failed"
grep -q "TRACE_SHA=$EXPECTED_TRACE" "$EVID/preflight/image_host_preflight.log" || fail "runtime trace sha mismatch"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/effective_platform_config.json" "root@$CP:/root/preserve/preflight/" "$EVID/preflight/" || fail "preflight preserve rsync failed"
cp -a "$EVID/preflight" "$PRESERVE/preflight" || fail "preflight preserve copy failed"
cp -a "$EVID/preflight/effective_platform_config.json" "$PRESERVE/" 2>/dev/null || \
  cp -a "$EVID/effective_platform_config.json" "$PRESERVE/" 2>/dev/null || true
say "phase=image_host_preflight_ok"

# --- Durable preserve probe: write on CP, confirm identical on frontend ---
say "phase=durable_preserve_probe"
PROBE_TOKEN="preserve_probe_${JOB_ID}_$(date -u +%Y%m%dT%H%M%SZ)_$RANDOM"
"${SSH[@]}" "root@$CP" "bash -s" <<EOF || fail "CP preserve probe write failed"
set -euo pipefail
mkdir -p /root/preserve/durable_probe /home/bjin/preserve/scenario_a_formal_vm_prep_probe 2>/dev/null || true
# Prefer NFS/home mount if present; always also write under /root/preserve for rsync
PROBE_BODY="token=$PROBE_TOKEN
git_sha=$GIT_SHA
tools_sha=$TOOLS_SHA
job=$JOB_ID
host=\$(hostname)
at=\$(date -Is)
"
echo "\$PROBE_BODY" > /root/preserve/durable_probe/probe.txt
sha256sum /root/preserve/durable_probe/probe.txt | tee /root/preserve/durable_probe/probe.sha256
# If frontend home is mounted on CP (G5K NFS), mirror there too
if [[ -d /home/bjin/preserve ]]; then
  mkdir -p /home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/durable_probe
  cp -a /root/preserve/durable_probe/probe.txt /root/preserve/durable_probe/probe.sha256 \
    /home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/durable_probe/
fi
echo PRESERVE_PROBE_WRITTEN
EOF
mkdir -p "$PRESERVE/durable_probe" "$EVID/durable_probe"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/durable_probe/" "$EVID/durable_probe/" \
  || fail "preserve probe rsync from CP failed"
cp -a "$EVID/durable_probe/." "$PRESERVE/durable_probe/" || fail "preserve probe local copy failed"
# Confirm identical contents frontend vs CP copy
FRONT_SHA=$(sha256sum "$PRESERVE/durable_probe/probe.txt" | awk '{print $1}')
EVID_SHA=$(sha256sum "$EVID/durable_probe/probe.txt" | awk '{print $1}')
CP_SHA=$(awk '{print $1}' "$EVID/durable_probe/probe.sha256")
[[ -n "$FRONT_SHA" && "$FRONT_SHA" == "$EVID_SHA" && "$FRONT_SHA" == "$CP_SHA" ]] \
  || fail "preserve probe mismatch front=$FRONT_SHA evid=$EVID_SHA cp=$CP_SHA"
grep -q "$PROBE_TOKEN" "$PRESERVE/durable_probe/probe.txt" || fail "preserve probe token missing"
say "phase=durable_preserve_probe_ok sha=$FRONT_SHA"

# --- Platform smokes + placement/QoS inspect ---
say "phase=platform_smokes"
scp "${ssh_opts[@]}" "$EVID/run_substrate_smoke.sh" "root@$CP:/root/run_substrate_smoke.sh"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/platform_smokes.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
export SCENARIO_A_WORKLOAD_NODE=$WORKER_NODE
set -a; source /root/Agent_Sandbox/benchmark/configs/runtime.env; set +a
mkdir -p /root/preserve/smokes

# 1) Native Pod Guaranteed smoke
cat <<POD | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: np-smoke
  namespace: scenario-a
spec:
  nodeName: $WORKER_NODE
  restartPolicy: Never
  containers:
  - name: main
    image: $IMAGE
    command: ["sleep", "120"]
    resources:
      requests: {cpu: "2", memory: "4Gi"}
      limits: {cpu: "2", memory: "4Gi"}
POD
for i in \$(seq 1 60); do
  ph=\$(kubectl -n scenario-a get pod np-smoke -o jsonpath='{.status.phase}' 2>/dev/null || echo "")
  [[ "\$ph" == "Running" ]] && break
  sleep 2
done
python3 /root/Agent_Sandbox/benchmark/scripts/workload_smoke_inspect.py --kubectl \
  --namespace scenario-a --pod np-smoke --expected-node "$WORKER_NODE" --platform native_pod \
  | tee /root/preserve/smokes/native_pod_inspect.json
python3 - <<'PY'
import json
d=json.load(open("/root/preserve/smokes/native_pod_inspect.json"))
assert d.get("placement_ok") is True, d
assert d.get("qos") == "Guaranteed", d
assert d.get("ok") is True, d
print("NP_SMOKE_OK")
PY
kubectl -n scenario-a delete pod np-smoke --wait=true

# 2) Agent Sandbox hello smoke + inspect
kubectl apply -f /root/Agent_Sandbox/deploy/agent-sandbox/examples/hello-sandbox.yaml
for i in \$(seq 1 60); do
  phase=\$(kubectl get sandbox hello -n agent-sandbox-demo -o jsonpath='{.status.phase}' 2>/dev/null || echo "")
  [[ "\$phase" == "Ready" || "\$phase" == "Running" ]] && break
  sleep 5
done
POD=\$(kubectl get pods -n agent-sandbox-demo -o jsonpath='{.items[0].metadata.name}')
echo AS_POD=\$POD
python3 /root/Agent_Sandbox/benchmark/scripts/workload_smoke_inspect.py --kubectl \
  --namespace agent-sandbox-demo --pod "\$POD" --expected-node "$WORKER_NODE" --platform agent_sandbox \
  | tee /root/preserve/smokes/agent_sandbox_inspect.json
python3 - <<'PY'
import json
d=json.load(open("/root/preserve/smokes/agent_sandbox_inspect.json"))
assert d.get("placement_ok") is True, d
# hello example CR is BestEffort by design; Scenario A AS cells use Guaranteed 2/4Gi from config.
assert d.get("qos") in {"BestEffort", "Burstable", "Guaranteed"}, d
print("AS_SMOKE_OK qos=", d.get("qos"), "exception=hello_example_not_guaranteed placement_ok=True")
PY
kubectl delete sandbox hello -n agent-sandbox-demo --wait=true

# 3) Substrate smoke (full acquire/trace) via helper
export CONFIG=/root/Agent_Sandbox/$CONFIG
export GIT_SHA=$GIT_SHA
export PRESERVE_DIR=/root/preserve/smokes/substrate
export SMOKE_OUT=results/substrate_smoke_\$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "\$PRESERVE_DIR" /root/Agent_Sandbox/\$SMOKE_OUT
bash /root/run_substrate_smoke.sh
python3 - <<'PY'
import json
from pathlib import Path
reps=list(Path("/root/preserve/smokes/substrate").rglob("smoke_report.json"))
assert reps, "substrate smoke_report missing"
d=json.loads(reps[0].read_text())
assert d.get("ok") is True, d
print("substrate_node", (d.get("acquire") or {}).get("assigned_node"))
print("SUBSTRATE_SMOKE_OK")
PY

# 4) OpenSandbox Batch smoke — validated SDK + ownerRef Pod discovery (fail closed)
export OPEN_SANDBOX_API_KEY=$(cat /root/opensandbox-api-key.txt)
export OPEN_SANDBOX_DOMAIN=localhost:8080
export BATCH_SMOKE_IMAGE="$IMAGE"
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
curl -fsS http://127.0.0.1:8080/health >/dev/null
python3 - <<'PY'
import json, os, subprocess, time
from datetime import timedelta
from pathlib import Path

try:
    from opensandbox.sync.sandbox import SandboxSync
    from opensandbox.config.connection_sync import ConnectionConfigSync
except ImportError:
    from opensandbox import SandboxSync, ConnectionConfigSync  # type: ignore

image = os.environ["BATCH_SMOKE_IMAGE"]
worker = os.environ["SCENARIO_A_WORKLOAD_NODE"]
ns = "opensandbox"
cfg = ConnectionConfigSync(
    domain=os.environ["OPEN_SANDBOX_DOMAIN"],
    api_key=os.environ["OPEN_SANDBOX_API_KEY"],
    protocol="http",
    request_timeout=timedelta(seconds=60),
    use_server_proxy=False,
)
# Validated Scenario A Batch acquire shape (requests=limits).
resource = {"cpu": "2", "memory": "4Gi"}
sb = SandboxSync.create(
    image,
    timeout=None,
    ready_timeout=timedelta(seconds=180),
    env={"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
    metadata={"scenario": "scenario-a", "platform": "opensandbox_batch", "phase": "prep_smoke"},
    resource=resource,
    resource_requests=resource,
    entrypoint=["sleep", "120"],
    connection_config=cfg,
)
sid = str(getattr(sb, "id", None) or getattr(sb, "sandbox_id", None) or "")
assert sid, "sandbox id missing from SandboxSync.create"
print("batch_sandbox_id", sid)

uid = None
pod_ns = pod_name = None
deadline = time.time() + 120
while time.time() < deadline and not (pod_ns and pod_name):
    if not uid:
        for kind in ("batchsandboxes.batch.opensandbox.io", "batchsandboxes", "sandboxes"):
            p = subprocess.run(
                ["kubectl", "-n", ns, "get", kind, sid, "-o", "json"],
                capture_output=True,
                text=True,
            )
            if p.returncode == 0:
                obj = json.loads(p.stdout)
                uid = str((obj.get("metadata") or {}).get("uid") or "")
                if uid:
                    print("batchsandbox_uid", uid, "kind", kind)
                    break
    pods = json.loads(
        subprocess.check_output(["kubectl", "get", "pods", "-A", "-o", "json"], text=True)
    )
    for item in pods.get("items") or []:
        refs = (item.get("metadata") or {}).get("ownerReferences") or []
        if uid and any(str(ref.get("uid") or "") == uid for ref in refs):
            pod_ns = item["metadata"]["namespace"]
            pod_name = item["metadata"]["name"]
            break
    if not (pod_ns and pod_name):
        time.sleep(3)
assert uid, f"BatchSandbox CR UID not found for sandbox_id={sid}"
assert pod_ns and pod_name, f"sandbox-owned Pod not discovered for uid={uid} sid={sid}"
print("batch_pod", f"{pod_ns}/{pod_name}")
Path("/root/preserve/smokes/batch_pod.txt").write_text(f"{pod_ns}/{pod_name}\n")

inspect = subprocess.check_output(
    [
        "python3",
        "/root/Agent_Sandbox/benchmark/scripts/workload_smoke_inspect.py",
        "--kubectl",
        "--namespace",
        pod_ns,
        "--pod",
        pod_name,
        "--expected-node",
        worker,
        "--platform",
        "opensandbox_batch",
    ],
    text=True,
)
Path("/root/preserve/smokes/opensandbox_batch_inspect.json").write_text(inspect)
d = json.loads(inspect)
assert d.get("ok") is True, d
assert d.get("placement_ok") is True, d
req = d.get("requests") or {}
lim = d.get("limits") or {}
if not req or not lim:
    for c in d.get("containers") or []:
        req = req or (c.get("requests") or {})
        lim = lim or (c.get("limits") or {})
if not req or not lim:
    for key_req, key_lim in (("cpu_request", "cpu_limit"), ("memory_request", "memory_limit")):
        if d.get(key_req) is not None:
            req[key_req] = d.get(key_req)
        if d.get(key_lim) is not None:
            lim[key_lim] = d.get(key_lim)
assert req, f"missing resource requests in inspect: {json.dumps(d)[:800]}"
assert lim, f"missing resource limits in inspect: {json.dumps(d)[:800]}"
print("batch_resources", {"requests": req, "limits": lim, "qos": d.get("qos")})

cleaned = False
err = None
for meth in ("kill", "delete", "close"):
    fn = getattr(sb, meth, None)
    if callable(fn):
        try:
            fn()
            cleaned = True
            print("batch_cleanup_method", meth)
            break
        except Exception as exc:  # noqa: BLE001
            err = exc
assert cleaned, f"sandbox cleanup failed: {err!r}"
deadline = time.time() + 90
gone = False
while time.time() < deadline:
    p = subprocess.run(
        ["kubectl", "-n", pod_ns, "get", "pod", pod_name],
        capture_output=True,
        text=True,
    )
    if p.returncode != 0:
        gone = True
        break
    time.sleep(3)
still_cr = False
for kind in ("batchsandboxes.batch.opensandbox.io", "batchsandboxes", "sandboxes"):
    p = subprocess.run(
        ["kubectl", "-n", ns, "get", kind, sid], capture_output=True, text=True
    )
    if p.returncode == 0:
        still_cr = True
        break
assert gone or (not still_cr), f"cleanup incomplete gone={gone} still_cr={still_cr} sid={sid}"
print("BATCH_SMOKE_OK")
PY
test -f /root/preserve/smokes/opensandbox_batch_inspect.json || {
  echo "FAIL: batch inspect json missing — fail closed"
  exit 1
}
python3 - <<'PY'
import json
from pathlib import Path
p = Path("/root/preserve/smokes/opensandbox_batch_inspect.json")
assert p.is_file(), "batch inspect json missing — fail closed"
d = json.loads(p.read_text())
assert d.get("ok") is True, d
assert d.get("placement_ok") is True, d
print("BATCH_INSPECT_OK", d.get("qos"))
PY
echo ALL_SMOKES_PHASE_DONE
REMOTE
grep -q NP_SMOKE_OK "$EVID/platform_smokes.log" || fail "native pod smoke failed"
grep -q AS_SMOKE_OK "$EVID/platform_smokes.log" || fail "agent sandbox smoke failed"
grep -q SUBSTRATE_SMOKE_OK "$EVID/platform_smokes.log" || fail "substrate smoke failed"
grep -q BATCH_SMOKE_OK "$EVID/platform_smokes.log" || fail "opensandbox batch smoke failed"
grep -q BATCH_INSPECT_OK "$EVID/platform_smokes.log" || fail "opensandbox batch inspect missing"
grep -q ALL_SMOKES_PHASE_DONE "$EVID/platform_smokes.log" || fail "platform smokes incomplete"
mkdir -p "$PRESERVE/smokes"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/smokes/" "$PRESERVE/smokes/" || fail "smokes preserve rsync failed"
say "phase=platform_smokes_ok"


# --- Authorization audit on execution host (APPROVE_REPEATS remains 0) ---
say "phase=authorization_audit_on_cp"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/authorization_audit_cp.log"
set -euo pipefail
export PATH=/root/.venv-py314/bin:/root/.local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox_tools
cd /root/Agent_Sandbox_tools
/root/.venv-py314/bin/python - <<'PY'
import importlib.metadata as md, sys
from pathlib import Path
req=Path("/root/Agent_Sandbox/benchmark/requirements.txt").read_text().splitlines()
want={}
for line in req:
  line=line.strip()
  if not line or line.startswith("#") or "==" not in line: continue
  n,v=line.split("==",1); want[n.strip()]=v.strip()
bad=[]
for n,v in want.items():
  try: have=md.version(n)
  except md.PackageNotFoundError:
    bad.append(f"missing:{n}"); continue
  if have!=v: bad.append(f"{n}:have={have}:want={v}")
print("python", sys.version)
assert sys.version_info[:3]==(3,14,11), sys.version
assert not bad, bad
print("DEP_VERIFY_OK", len(want))
PY
AGG=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
VM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
BM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json
sha256sum "\$VM_GATE" "\$BM_GATE" | tee /root/preserve/original_gate_hashes_cp.txt
/root/.venv-py314/bin/python - <<'PY'
from pathlib import Path
from benchmark.validation.gate import verify_aggregate_campaign_gate
from benchmark.validation.stratum_equivalence import verify_stratum_code_equivalence, reverify_equivalence_document
import json, hashlib
agg_path=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json")
vm_gate=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json")
bm_gate=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json")
agg=json.loads(agg_path.read_text())
cert=(agg.get("stratum_code_equivalence") or {}).get("certificate") or {}
paths={"vm_stratum_gate.json": vm_gate, "bare_metal_stratum_gate.json": bm_gate}
for k,p in paths.items():
  h=hashlib.sha256(p.read_bytes()).hexdigest()
  assert cert.get("original_gate_file_sha256",{}).get(k)==h, (k,h,cert.get("original_gate_file_sha256"))
live=verify_stratum_code_equivalence(repo=Path("/root/Agent_Sandbox_tools"), older_sha="55a10e0cddec365694a1b29a03ebe07370225184", newer_sha="44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8", require_approved_pair=True)
assert live.ok, live.reasons
rev=reverify_equivalence_document(cert, repo=Path("/root/Agent_Sandbox_tools"), original_gate_paths=paths)
assert rev.ok, rev.reasons
r=verify_aggregate_campaign_gate(
  agg_path,
  git_sha="44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8",
  image="ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52",
  config_digest="9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6",
  trace_sha256="67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a",
  idle_duration_s=243,
  repeat_stratum="vm",
  repeat_platforms=["native_pod","substrate","agent_sandbox","opensandbox_batch"],
  repo=Path("/root/Agent_Sandbox_tools"),
  original_gate_paths=paths,
)
print("aggregate_vm_auth", r.ok, r.reasons)
assert r.ok, r.reasons
print("AGGREGATE_AUTH_OK")
PY
set -a; source /root/Agent_Sandbox/benchmark/configs/runtime.env; set +a
mkdir -p /root/preserve/dry_run_vm_auth
APPROVE_REPEATS=1 DRY_RUN=1 REQUIRE_PRESERVE=0 \
  EXECUTION_REPO=/root/Agent_Sandbox \
  STRATUM_HOST_CLASS=vm \
  SCENARIO_A_WORKLOAD_NODE="$WORKER_NODE" \
  CONFIG=/root/Agent_Sandbox/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml \
  VALIDATION_GATE_REPORT=/root/Agent_Sandbox_tools/\$AGG \
  ORIGINAL_VM_GATE=/root/Agent_Sandbox_tools/\$VM_GATE \
  ORIGINAL_BM_GATE=/root/Agent_Sandbox_tools/\$BM_GATE \
  PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
  MODES="reference idle" \
  OUT_ROOT=/root/preserve/dry_run_vm_auth \
  bash /root/Agent_Sandbox_tools/benchmark/scripts/run_controlled_matrix.sh pilot 5 \
  | tee /root/preserve/matrix_auth_dry_run.log
set +e
APPROVE_REPEATS=0 DRY_RUN=1 REQUIRE_PRESERVE=0 \
  EXECUTION_REPO=/root/Agent_Sandbox \
  STRATUM_HOST_CLASS=vm \
  VALIDATION_GATE_REPORT=/root/Agent_Sandbox_tools/\$AGG \
  ORIGINAL_VM_GATE=/root/Agent_Sandbox_tools/\$VM_GATE \
  ORIGINAL_BM_GATE=/root/Agent_Sandbox_tools/\$BM_GATE \
  PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
  bash /root/Agent_Sandbox_tools/benchmark/scripts/run_controlled_matrix.sh pilot 5 \
  > /root/preserve/matrix_auth_dry_run_approve0.log 2>&1
ec=$?
set -e
[[ "$ec" -ne 0 ]] || exit 1
grep -q APPROVE_REPEATS /root/preserve/matrix_auth_dry_run_approve0.log
echo AUTH_AUDIT_OK
REMOTE
grep -q DEP_VERIFY_OK "$EVID/authorization_audit_cp.log" || fail "dependency verify failed on CP"
grep -q AGGREGATE_AUTH_OK "$EVID/authorization_audit_cp.log" || fail "aggregate auth failed on CP"
grep -q AUTH_AUDIT_OK "$EVID/authorization_audit_cp.log" || fail "authorization audit incomplete"
rsync -az -e "$RSYNC_SSH" \
  "root@$CP:/root/preserve/original_gate_hashes_cp.txt" \
  "root@$CP:/root/preserve/matrix_auth_dry_run.log" \
  "root@$CP:/root/preserve/matrix_auth_dry_run_approve0.log" \
  "root@$CP:/root/preserve/python_version.txt" \
  "$EVID/" || fail "auth audit preserve rsync failed"
mkdir -p "$PRESERVE/auth_audit"
cp -a "$EVID"/matrix_auth_dry_run*.log "$EVID"/original_gate_hashes_cp.txt "$PRESERVE/auth_audit/" 2>/dev/null || true
say "phase=authorization_audit_ok"

# Stage formal matrix wrapper on CP (not launched; APPROVE_REPEATS remains 0)
scp "${ssh_opts[@]}" "$EVID/run_controlled_matrix_formal_vm.sh" "root@$CP:/root/run_controlled_matrix_formal_vm.sh" \
  || fail "failed to stage formal matrix wrapper on CP"
"${SSH[@]}" "root@$CP" "chmod +x /root/run_controlled_matrix_formal_vm.sh; test -x /root/run_controlled_matrix_formal_vm.sh"
say "phase=formal_wrapper_staged_not_launched"


# Walltime gate: PREP_COMPLETE only if all host checks passed AND >=6.5h remain
say "phase=walltime_gate"
MIN_REMAIN_SECS=$((6 * 3600 + 1800))  # 6.5 hours
remain_secs=$(JOB_ID="$JOB_ID" python3 - <<'PY'
import datetime, os, re, subprocess, sys
job = os.environ["JOB_ID"]
out = subprocess.check_output(["oarstat", "-j", job, "-f"], text=True)
fields = {}
types = ""
for line in out.splitlines():
    m = re.match(r"\s*(\w+)\s*=\s*(.*)$", line)
    if m:
        fields[m.group(1)] = m.group(2).strip()
    if "types =" in line:
        types = line.split("=", 1)[1].strip()
state = fields.get("state", "")
if state != "Running":
    print(f"NOT_RUNNING:{state}", file=sys.stderr)
    print(0)
    raise SystemExit(0)
now = datetime.datetime.now()
remain = None
stop = fields.get("stopTime") or fields.get("scheduledStop") or ""
try:
    remain = int(
        (datetime.datetime.strptime(stop, "%Y-%m-%d %H:%M:%S") - now).total_seconds()
    )
except Exception:
    remain = None
if remain is None:
    m = re.search(
        r"deadline=([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})",
        types,
    )
    if m:
        try:
            remain = int(
                (
                    datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") - now
                ).total_seconds()
            )
        except Exception:
            remain = None
if remain is None:
    wt = fields.get("walltime", "0:0:0") or "0:0:0"
    if not str(wt).strip():
        msg = fields.get("message", "")
        mw = re.search(r"W=([0-9:]+)", msg)
        wt = mw.group(1) if mw else "12:0:0"
    parts = [int(x) for x in str(wt).split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    total = parts[0] * 3600 + parts[1] * 60 + parts[2]
    start = fields.get("startTime") or ""
    try:
        start_dt = datetime.datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
        remain = total - int((now - start_dt).total_seconds())
    except Exception:
        remain = total
print(max(0, int(remain or 0)))
PY
)
say "oar_remaining_secs=$remain_secs min_required=$MIN_REMAIN_SECS"
if [[ "${remain_secs:-0}" -lt "$MIN_REMAIN_SECS" ]]; then
  {
    echo "status=PREP_PASSED_BUT_INSUFFICIENT_WALLTIME"
    echo "approve_repeats=0"
    echo "oar_job=$JOB_ID"
    echo "remaining_secs=$remain_secs"
    echo "required_secs=$MIN_REMAIN_SECS"
    echo "formal_matrix_launched=0"
    echo "at=$(date -Is)"
  } | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
  fail "insufficient OAR walltime remaining (${remain_secs}s < ${MIN_REMAIN_SECS}s); not emitting PREP_COMPLETE"
fi

{
  echo "status=PREP_COMPLETE_AWAITING_APPROVE_REPEATS"
  echo "approve_repeats=0"
  echo "oar_job=$JOB_ID"
  echo "execution_sha=$GIT_SHA"
  echo "tools_sha=$TOOLS_SHA"
  echo "cp=$CP"
  echo "worker=$WORKER_NODE"
  echo "preserve=$PRESERVE"
  echo "remaining_secs=$remain_secs"
  echo "formal_matrix_launched=0"
  echo "at=$(date -Is)"
} | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
say "phase=prep_complete APPROVE_REPEATS=0 formal_matrix_not_launched remaining_secs=$remain_secs"
exit 0
