#!/usr/bin/env bash
# Eight-cell VM-stratum validation on OAR 4385937 / tip ea1e753.
# Substrate pin 90c70ed → capacity preflight → py3.14 suite → smoke →
# NP+Substrate+AS+Batch reference/idle matrix. No APPROVE_REPEATS / Fast / suspend.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=ea1e753b5021f8848390e56bbdbeb56449c26f88
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
KEY="$DEPLOY_DIR/.ephemeral_ssh/id_ed25519_reservation"
SUBSTRATE_PIN=90c70ed99d806e449f2061c81c67e1be0adc6e67
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
JOB_ID=${JOB_ID:-$(cat /tmp/scenario_a_oar_job.txt 2>/dev/null || true)}
JOB_ID=${JOB_ID:?JOB_ID required}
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

say "phase=start git_sha=$GIT_SHA job=$JOB_ID platforms=native_pod,substrate,agent_sandbox,opensandbox_batch"

# --- Preconditions ---
[[ -f "$KEY" ]] || fail "ephemeral key missing: $KEY"
st=$(oarstat -j "$JOB_ID" -f 2>/dev/null | awk -F'= ' '/^[[:space:]]*state =/{print $2; exit}' || echo MISSING)
[[ "$st" == "Running" ]] || fail "OAR $JOB_ID state=$st (need Running)"
local_sha=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)
[[ "$local_sha" == "$GIT_SHA" ]] || fail "local HEAD $local_sha != freeze $GIT_SHA"
CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
W=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/all_node_list")
while read -r h; do
  [[ -n "$h" && "$h" != "$CP" ]] && W=$h && break
done < "$DEPLOY_DIR/all_node_list"
say "phase=nodes CP=$CP W=$W oar_state=$st"
{
  echo "CP=$CP"
  echo "W=$W"
  echo "JOB=$JOB_ID"
  echo "GIT_SHA=$GIT_SHA"
  echo "SUBSTRATE_PIN=$SUBSTRATE_PIN"
} > "$EVID/nodes.txt"

mkdir -p "$PRESERVE/preflight_probe"
echo "probe $(date -Is) git=$GIT_SHA job=$JOB_ID" > "$PRESERVE/preflight_probe/ok.txt"
case "$PRESERVE" in
  /home/bjin/*) ;;
  *) fail "PRESERVE_DIR not under durable home: $PRESERVE" ;;
esac
say "phase=preserve_probe_ok path=$PRESERVE"

# --- Rsync clean tip (include runtime.env; exclude bulky artifacts) ---
say "phase=rsync_tip"
rsync -az --delete \
  --exclude 'artifacts/' \
  --exclude 'results/' \
  --exclude 'research/weeks/week-06-07/artifacts/' \
  --exclude 'deploy/cluster-enoslib/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib-day/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib/archive_*/' \
  --exclude 'deploy/cluster-enoslib-day/archive_*/' \
  -e "$RSYNC_SSH" \
  /home/bjin/Agent_Sandbox/ "root@$CP:/root/Agent_Sandbox/" \
  2>&1 | tee "$EVID/rsync_agent_sandbox.log" | tail -20
# Ensure gitignored runtime.env is present on CP
rsync -az -e "$RSYNC_SSH" \
  /home/bjin/Agent_Sandbox/benchmark/configs/runtime.env \
  "root@$CP:/root/Agent_Sandbox/benchmark/configs/runtime.env"
"${SSH[@]}" "root@$CP" "git config --global --add safe.directory /root/Agent_Sandbox; TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD); echo TREE=\$TREE; test \"\$TREE\" = \"$GIT_SHA\"" \
  || fail "GIT_SHA mismatch after rsync"
say "phase=rsync_ok"

# --- Confirm OpenSandbox capacity relief BEFORE Substrate ---
say "phase=opensandbox_capacity_verify_pre"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/opensandbox_capacity_pre.txt"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway opensandbox-server \
  -o custom-columns=NAME:.metadata.name,REPLICAS:.spec.replicas,REQ:.spec.template.spec.containers[0].resources.requests
GW_R=$(kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway -o jsonpath='{.spec.replicas}')
GW_M=$(kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway -o jsonpath='{.spec.template.spec.containers[0].resources.requests.memory}')
SV_M=$(kubectl -n opensandbox-system get deploy opensandbox-server -o jsonpath='{.spec.template.spec.containers[0].resources.requests.memory}')
echo "gateway_replicas=$GW_R gateway_mem=$GW_M server_mem=$SV_M"
[[ "$GW_R" == "1" ]] || { echo CAPACITY_FAIL; exit 1; }
[[ "$GW_M" == "512Mi" ]] || { echo CAPACITY_FAIL; exit 1; }
[[ "$SV_M" == "512Mi" ]] || { echo CAPACITY_FAIL; exit 1; }
# Ensure port-forward
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
curl -fsS http://127.0.0.1:8080/health
echo
echo OS_CAPACITY_OK
REMOTE
grep -q OS_CAPACITY_OK "$EVID/opensandbox_capacity_pre.txt" || fail "OpenSandbox capacity relief not applied"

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
CONTROL_PLANE_HOST=virtual-158-28-1
CONTROL_PLANE_IP=10.158.28.1
WORKER_HOSTS="virtual-158-28-2"
KUBECONFIG=/etc/kubernetes/admin.conf
KUBE_CONTEXT=kubernetes-admin@kubernetes
REGISTRY_ENDPOINT=10.158.28.1:5000
KO_REPOSITORY=10.158.28.1:5000/substrate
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
W_IP=\$(kubectl --kubeconfig=/etc/kubernetes/admin.conf get nodes -l '!node-role.kubernetes.io/control-plane' -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
sed -i "s|^CONTROL_PLANE_HOST=.*|CONTROL_PLANE_HOST=\${CP_HOST}|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^CONTROL_PLANE_IP=.*|CONTROL_PLANE_IP=\${CP_IP}|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^WORKER_HOSTS=.*|WORKER_HOSTS=\"\${W_HOST}\"|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^REGISTRY_ENDPOINT=.*|REGISTRY_ENDPOINT=\${CP_IP}:5000|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
sed -i "s|^KO_REPOSITORY=.*|KO_REPOSITORY=\${CP_IP}:5000/substrate|" /root/sandbox-platforms/substrate/deploy/substrate/config.env
echo '=== config.env ==='
cat /root/sandbox-platforms/substrate/deploy/substrate/config.env
echo BOOTSTRAP_OK
REMOTE
grep -q BOOTSTRAP_OK "$EVID/substrate_bootstrap.log" || fail "substrate bootstrap failed"

say "phase=substrate_deploy_all"
"${SSH[@]}" "root@$CP" 'nohup bash -lc "export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH; cd /root/sandbox-platforms/substrate; deploy/substrate/deploy-all.sh" > /root/preserve/substrate-deploy-all.log 2>&1 & echo $!' \
  | tee "$EVID/substrate.pid"

for i in $(seq 1 200); do
  st=$("${SSH[@]}" "root@$CP" 'if pgrep -f "[d]eploy/substrate/deploy-all.sh" >/dev/null; then echo RUNNING; else echo EXITED; fi' || echo SSH_FAIL)
  if "${SSH[@]}" "root@$CP" 'grep -q "lifecycle verification passed" /root/preserve/substrate-deploy-all.log' && [[ "$st" != RUNNING ]]; then
    say "substrate_log_passed_and_exited poll=$i"
    break
  fi
  tail=$("${SSH[@]}" "root@$CP" 'tail -1 /root/preserve/substrate-deploy-all.log' 2>/dev/null || true)
  if (( i % 2 == 1 )); then
    say "substrate_poll=$i state=$st tail=$tail"
  fi
  if [[ "$st" == EXITED ]]; then
    break
  fi
  # Walltime guard: stop if less than ~90m remaining before matrix
  rem_h=$(python3 - <<'PY'
from datetime import datetime, timezone, timedelta
start=datetime(2026,12,14,13,53,31,tzinfo=timezone(timedelta(hours=1)))
now=datetime.now(timezone(timedelta(hours=1)))
print((start+timedelta(hours=8)-now).total_seconds()/3600)
PY
)
  if python3 -c "import sys; sys.exit(0 if float('$rem_h') < 1.5 else 1)"; then
    fail "insufficient walltime during substrate deploy (remaining_h=$rem_h)"
  fi
  sleep 30
done
"${SSH[@]}" "root@$CP" 'tail -150 /root/preserve/substrate-deploy-all.log' > "$EVID/substrate_deploy_final.txt" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/substrate-deploy-all.log" "$EVID/" || true
if ! grep -q 'lifecycle verification passed' "$EVID/substrate_deploy_final.txt" \
  && ! grep -q 'lifecycle verification passed' "$EVID/substrate-deploy-all.log" 2>/dev/null; then
  fail "substrate deploy did not pass lifecycle verification"
fi
say "phase=substrate_ok"

# --- Capacity preflight AFTER Substrate ---
say "phase=capacity_preflight_post_substrate"
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE' 2>&1 | tee "$EVID/capacity_preflight_post_substrate.json"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH="/root/.venv-py314/bin:/root/.local/bin:$PATH"
export PYTHONPATH=/root/Agent_Sandbox
cd /root/Agent_Sandbox
python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi
REMOTE
python3 - <<PY || fail "capacity preflight failed after Substrate"
import json,re,sys
from pathlib import Path
text=Path("$EVID/capacity_preflight_post_substrate.json").read_text()
# may have leading kubectl warnings; find JSON object
m=re.search(r'\{[\s\S]*\}\s*$', text.strip())
assert m, text[:500]
doc=json.loads(m.group(0))
print("capacity_ok", doc.get("ok"), "workers", doc.get("workers"))
assert doc.get("ok") is True
PY
say "phase=capacity_preflight_ok"

# --- Python 3.14 + offline suite + image cache + SSH/cgroup ---
say "phase=preflight_suite"
mkdir -p "$EVID/preflight"
"${SSH[@]}" "root@$CP" "bash -s" <<PRE 2>&1 | tee "$EVID/preflight/preflight.console.log"
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox
hash -r
which python3
python3 --version
test "\$(python3 -c 'import sys; print(f\"{sys.version_info.major}.{sys.version_info.minor}\")')" = "3.14"
kubectl get nodes -o wide
ssh -n -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no root@$W \
  'hostname; mount | grep cgroup2; ls /sys/fs/cgroup/kubepods 2>/dev/null | head || true; echo CGROUP_OK'
# Consistent image cache on CP + worker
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
# Record effective platform config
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

# --- Substrate smoke ---
say "phase=smoke"
scp "${ssh_opts[@]}" "$EVID/run_substrate_smoke.sh" "root@$CP:/root/run_substrate_smoke.sh"
SMOKE_OUT="results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)"
"${SSH[@]}" "root@$CP" "chmod +x /root/run_substrate_smoke.sh; export KUBECONFIG=/etc/kubernetes/admin.conf PATH=/root/.venv-py314/bin:/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH PYTHONPATH=/root/Agent_Sandbox GIT_SHA=$GIT_SHA PRESERVE_DIR=/root/preserve/smoke SMOKE_OUT=$SMOKE_OUT; mkdir -p /root/preserve/smoke /root/Agent_Sandbox/$SMOKE_OUT; bash /root/run_substrate_smoke.sh" \
  2>&1 | tee "$EVID/smoke.console.log"
grep -q '"ok": true' "$EVID/smoke.console.log" || fail "smoke failed"
mkdir -p "$PRESERVE/smoke"
rsync -az -e "$RSYNC_SSH" \
  "root@$CP:/root/Agent_Sandbox/$SMOKE_OUT/" \
  "root@$CP:/root/preserve/smoke/" \
  "$PRESERVE/smoke/" || fail "smoke preserve rsync failed"
test -n "$(find "$PRESERVE/smoke" -name smoke_report.json 2>/dev/null | head -1)" || fail "smoke report missing in preserve"
say "phase=smoke_ok"

# Walltime check before matrix
rem_h=$(python3 - <<'PY'
from datetime import datetime, timezone, timedelta
start=datetime(2026,12,14,13,53,31,tzinfo=timezone(timedelta(hours=1)))
now=datetime.now(timezone(timedelta(hours=1)))
print((start+timedelta(hours=8)-now).total_seconds()/3600)
PY
)
say "phase=walltime_before_matrix remaining_h=$rem_h"
python3 -c "import sys; sys.exit(0 if float('$rem_h') >= 2.0 else 1)" \
  || fail "insufficient walltime for eight-cell matrix (remaining_h=$rem_h)"

# --- Eight-cell matrix ---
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
# Ensure OpenSandbox port-forward
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f \"port-forward.*opensandbox-server\" 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
cd /root/Agent_Sandbox
which python3
python3 --version
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
'" 2>&1 | tee "$EVID/eight_cell.console.log"
MATRIX_RC=${PIPESTATUS[0]}
set -e

kill "$SYNC_PID" 2>/dev/null || true
wait "$SYNC_PID" 2>/dev/null || true

# Final preserve sync
mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" \
  || fail "final results rsync failed"

# Evaluate gate
python3 - <<PY || fail "eight-cell gate not PASS"
import json,sys
from pathlib import Path
root=Path("$PRESERVE/matrix_${STAMP}_results")
accs=sorted(root.glob("*.acceptance.json"))
print("acceptance_files", [p.name for p in accs])
assert len(accs) >= 8, f"expected >=8 acceptance files, got {len(accs)}"
fails=[]
for p in accs:
  d=json.loads(p.read_text())
  print(p.name, d.get("verdict"))
  if d.get("verdict") != "PASS":
    fails.append((p.name, d.get("verdict"), d.get("reasons")))
vg=root/"validation_gate.json"
assert vg.is_file(), "validation_gate.json missing"
gate=json.loads(vg.read_text())
print("gate_pass", gate.get("gate_pass"), "counts", gate.get("verdict_counts"))
# stratum gate if present
for name in ("vm_stratum_gate.json", "stratum_validation_gate.json"):
  sp=root/name
  if sp.is_file():
    sg=json.loads(sp.read_text())
    print(name, "pass", sg.get("gate_pass") or sg.get("ok") or sg.get("pass"))
if fails or not gate.get("gate_pass"):
  print("FAILS", fails)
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
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
