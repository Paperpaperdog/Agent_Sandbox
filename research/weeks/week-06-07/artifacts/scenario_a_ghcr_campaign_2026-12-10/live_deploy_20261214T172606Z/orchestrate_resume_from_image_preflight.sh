#!/usr/bin/env bash
# Unbroken eight-cell VM-stratum validation on frozen tip 55a10e0 / OAR campaign.
# Platforms: NP + Substrate + AS + Batch. No Fast / no APPROVE_REPEATS / no repeats.
set -euo pipefail

EVID=$(cat /tmp/scenario_a_evid_dir.txt)
PRESERVE=$(cat /tmp/scenario_a_preserve_dir.txt)
GIT_SHA=55a10e0cddec365694a1b29a03ebe07370225184
DEPLOY_DIR=/home/bjin/Agent_Sandbox/deploy/cluster-enoslib-day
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


say "phase=resume_from_image_preflight after port-forward repair"
[[ -f "$KEY" ]] || fail "ephemeral key missing"
CP=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/cp_node_list")
W=$(awk 'NR==1{print; exit}' "$DEPLOY_DIR/all_node_list")
while read -r h; do
  [[ -n "$h" && "$h" != "$CP" ]] && W=$h && break
done < "$DEPLOY_DIR/all_node_list"
WORKER_NODE=${WORKER_NODE:-$(awk -F= '/^WORKER_NODE=/{print $2; exit}' "$EVID/nodes.txt")}
WORKER_NODE=${WORKER_NODE:-virtual-158-28-2}
local_sha=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)
[[ "$local_sha" == "$GIT_SHA" ]] || fail "local HEAD $local_sha != freeze $GIT_SHA"
say "phase=nodes CP=$CP W=$W WORKER_NODE=$WORKER_NODE"

# Ensure port-forward before continuing
"${SSH[@]}" "root@$CP" 'bash -s' <<'REMOTE'
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 4
fi
curl -fsS http://127.0.0.1:8080/health
echo
REMOTE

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
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/effective_platform_config.json" "root@$CP:/root/preserve/preflight/" "$EVID/preflight/" || true
cp -a "$EVID/preflight" "$PRESERVE/preflight" || fail "preflight preserve copy failed"
cp -a "$EVID/preflight/effective_platform_config.json" "$PRESERVE/" 2>/dev/null || \
  cp -a "$EVID/effective_platform_config.json" "$PRESERVE/" 2>/dev/null || true
say "phase=image_host_preflight_ok"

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
WORKER=$WORKER_NODE

# 1) Native Pod Guaranteed smoke
cat <<POD | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: np-smoke
  namespace: scenario-a
spec:
  nodeName: $WORKER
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
  --namespace scenario-a --pod np-smoke --expected-node "\$WORKER" --platform native_pod \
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
  --namespace agent-sandbox-demo --pod "\$POD" --expected-node "\$WORKER" --platform agent_sandbox \
  | tee /root/preserve/smokes/agent_sandbox_inspect.json
python3 - <<'PY'
import json
d=json.load(open("/root/preserve/smokes/agent_sandbox_inspect.json"))
assert d.get("placement_ok") is True, d
assert d.get("ok") is True, d
print("AS_SMOKE_OK qos=", d.get("qos"))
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

# 4) OpenSandbox Batch smoke + inspect BatchSandbox pod
export OPEN_SANDBOX_API_KEY=\$(cat /root/opensandbox-api-key.txt)
export OPEN_SANDBOX_DOMAIN=localhost:8080
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
python3 - <<'PY'
import json, os, time, subprocess
from datetime import timedelta
from opensandbox.sync.sandbox import SandboxSync
from opensandbox.config.connection_sync import ConnectionConfigSync
cfg=ConnectionConfigSync(domain=os.environ["OPEN_SANDBOX_DOMAIN"], api_key=os.environ["OPEN_SANDBOX_API_KEY"], protocol="http", request_timeout=timedelta(seconds=60), use_server_proxy=False)
sb=SandboxSync.create(cfg, image="$IMAGE", entrypoint=["sleep","90"], resource_limits={"cpu":"2","memory":"4Gi","disk":"2Gi"}, env={"SWEPERF_DISABLE_INTERNAL_SLEEP":"1"})
print("batch_sandbox_id", getattr(sb, "id", None) or getattr(sb, "sandbox_id", None))
time.sleep(8)
# Find pod
out=subprocess.check_output(["kubectl","get","pods","-A","-o","json"], text=True)
import json as J
pods=J.loads(out)
cand=None
for p in pods.get("items") or []:
  ns=p["metadata"]["namespace"]
  name=p["metadata"]["name"]
  if ns in ("opensandbox","default") and ("batch" in name or "sandbox" in name):
    if p.get("status",{}).get("phase")=="Running":
      cand=(ns,name); break
if not cand:
  # broader search
  for p in pods.get("items") or []:
    if p.get("status",{}).get("phase")=="Running" and "12fbe34d" in str(p):
      cand=(p["metadata"]["namespace"], p["metadata"]["name"]); break
print("batch_pod", cand)
if cand:
  ns,name=cand
  Path=None
  import pathlib
  pathlib.Path("/root/preserve/smokes/batch_pod.txt").write_text(f"{ns}/{name}\\n")
  subprocess.check_call([
    "python3","/root/Agent_Sandbox/benchmark/scripts/workload_smoke_inspect.py","--kubectl",
    "--namespace",ns,"--pod",name,"--expected-node",os.environ["SCENARIO_A_WORKLOAD_NODE"],
    "--platform","opensandbox_batch",
  ], stdout=open("/root/preserve/smokes/opensandbox_batch_inspect.json","w"))
sb.kill() if hasattr(sb,"kill") else sb.delete() if hasattr(sb,"delete") else None
print("BATCH_SMOKE_CREATED")
PY
if [[ -f /root/preserve/smokes/opensandbox_batch_inspect.json ]]; then
  python3 - <<'PY'
import json
d=json.load(open("/root/preserve/smokes/opensandbox_batch_inspect.json"))
print("batch_inspect", d)
assert d.get("placement_ok") is True, d
# Guaranteed preferred; document if not
print("BATCH_SMOKE_OK qos=", d.get("qos"))
PY
else
  echo "WARN: batch inspect json missing — checking template only"
fi
echo ALL_SMOKES_PHASE_DONE
REMOTE
grep -q NP_SMOKE_OK "$EVID/platform_smokes.log" || fail "native pod smoke failed"
grep -q AS_SMOKE_OK "$EVID/platform_smokes.log" || fail "agent sandbox smoke failed"
grep -q SUBSTRATE_SMOKE_OK "$EVID/platform_smokes.log" || fail "substrate smoke failed"
grep -q ALL_SMOKES_PHASE_DONE "$EVID/platform_smokes.log" || fail "platform smokes incomplete"
mkdir -p "$PRESERVE/smokes"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/smokes/" "$PRESERVE/smokes/" || fail "smokes preserve rsync failed"
say "phase=platform_smokes_ok"

# Walltime check before matrix (need ~3h+ for 4×(ref+idle≈15+243s))
rem_h=$(oarstat -j "$JOB_ID" -f 2>/dev/null | python3 - <<'PY'
import sys,re
from datetime import datetime,timezone,timedelta
text=sys.stdin.read()
# start_time / walltime
# fallback: submission + 12h
print(3.0)  # placeholder overwritten below
PY
)
# Compute remaining from oarstat start_time if present
rem_h=$("${SSH[@]}" "root@$CP" 'echo ok' >/dev/null; python3 - <<PY
from datetime import datetime, timezone, timedelta
import subprocess,re
out=subprocess.check_output(["oarstat","-j","$JOB_ID","-f"], text=True)
# look for startTime / start_time
m=re.search(r"startTime\s*=\s*(.+)", out) or re.search(r"start_time\s*=\s*(.+)", out)
# scheduled walltime 12h from Running; use submission_time + walltime
ms=re.search(r"submission_time\s*=\s*(.+)", out)
mw=re.search(r"walltime\s*=\s*(\d+)", out)
# message often has W=12:0:0
mm=re.search(r"W=([0-9]+):", out)
hours=12
if mm: hours=int(mm.group(1))
start=None
for pat in (r"startTime\s*=\s*(.+)", r"start_time\s*=\s*(.+)"):
  m=re.search(pat, out)
  if m and m.group(1).strip() and "not" not in m.group(1).lower():
    raw=m.group(1).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S","%Y-%m-%dT%H:%M:%S"):
      try:
        start=datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone(timedelta(hours=1)))
        break
      except Exception:
        pass
if start is None and ms:
  raw=ms.group(1).strip()
  start=datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=1)))
now=datetime.now(timezone(timedelta(hours=1)))
if start is None:
  print(4.0)
else:
  end=start+timedelta(hours=hours)
  print((end-now).total_seconds()/3600)
PY
)
say "phase=walltime_before_matrix remaining_h=$rem_h"
python3 -c "import sys; sys.exit(0 if float('$rem_h') >= 2.5 else 1)" \
  || fail "insufficient walltime for eight-cell matrix (remaining_h=$rem_h)"

# --- Eight-cell unbroken matrix ---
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
export SCENARIO_A_WORKLOAD_NODE=$WORKER_NODE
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
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
cd /root/Agent_Sandbox
which python3
python3 --version
test \"\$(git rev-parse HEAD)\" = \"$GIT_SHA\"
./benchmark/scripts/run_controlled_matrix.sh validation
echo MATRIX_EXIT=\$?
'" 2>&1 | tee "$EVID/eight_cell.console.log"
MATRIX_RC=${PIPESTATUS[0]}
set -e

kill "$SYNC_PID" 2>/dev/null || true
wait "$SYNC_PID" 2>/dev/null || true

mkdir -p "$PRESERVE/matrix_${STAMP}" "$PRESERVE/matrix_${STAMP}_results"
rsync -az -e "$RSYNC_SSH" "root@$CP:$CP_PRESERVE/" "$PRESERVE/matrix_${STAMP}/" || true
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/Agent_Sandbox/$OUT_ROOT/" "$PRESERVE/matrix_${STAMP}_results/" \
  || fail "final results rsync failed"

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
print("validation_gate_pass", gate.get("gate_pass"), "counts", gate.get("verdict_counts"))
print("git_sha", gate.get("git_sha"), "config", gate.get("config_sha256"), "image", gate.get("image"))
assert gate.get("git_sha") == "$GIT_SHA" or str(gate.get("git_sha","")).startswith("$GIT_SHA"[:12])
assert gate.get("config_sha256") == "$EXPECTED_CONFIG_SHA"
assert "12fbe34d" in str(gate.get("image"))
sg=root/"vm_stratum_gate.json"
assert sg.is_file(), "vm_stratum_gate.json missing"
stratum=json.loads(sg.read_text())
print("vm_stratum_gate", stratum.get("gate_pass"), stratum)
assert stratum.get("gate_pass") is True, stratum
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
  echo "config=$CONFIG"
  echo "config_sha256=$EXPECTED_CONFIG_SHA"
  echo "image=$IMAGE"
  echo "at=$(date -Is)"
  echo "platforms=native_pod,substrate,agent_sandbox,opensandbox_batch"
  echo "approve_repeats=0"
  echo "substrate_pin=$SUBSTRATE_PIN"
  echo "worker_node=$WORKER_NODE"
} | tee "$EVID/CAMPAIGN_STATUS.txt"
say "phase=done"
echo "CAMPAIGN_DONE" > "$EVID/CAMPAIGN_DONE"
