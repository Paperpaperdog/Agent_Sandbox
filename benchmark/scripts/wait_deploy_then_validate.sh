#!/usr/bin/env bash
# Wait for EnOSlib 01-deploy (pid or log), then Substrate + image + validation matrix.
set -euo pipefail
ROOT=/home/bjin/Agent_Sandbox
DEPLOY_LOG=${DEPLOY_LOG:-/tmp/enoslib-12h-deploy.log}
DEPLOY_PID=${DEPLOY_PID:-}

echo "[$(date -u +%H:%M:%SZ)] waiting for EnOSlib deploy..."
while true; do
  if grep -q 'Kubernetes clusters are ready' "$DEPLOY_LOG" 2>/dev/null; then
    break
  fi
  if [[ -n "$DEPLOY_PID" ]] && ! kill -0 "$DEPLOY_PID" 2>/dev/null; then
    if grep -q 'Kubernetes clusters are ready\|All Kubernetes clusters have been created' "$DEPLOY_LOG" 2>/dev/null; then
      break
    fi
    echo "deploy process exited without ready marker; last log:"
    tail -40 "$DEPLOY_LOG"
    exit 1
  fi
  sleep 30
done
echo "[$(date -u +%H:%M:%SZ)] EnOSlib ready"
CP=$(head -1 "$ROOT/deploy/cluster-enoslib/cp_node_list")
echo "CP=$CP"
export CP

# Sync repo (exclude huge tar from general sync; copy separately)
rsync -az \
  --exclude '.git' \
  --exclude 'artifacts/sweperf-regen-20261207/image/*.tar' \
  --exclude 'results/' \
  "$ROOT/" "root@${CP}:/root/Agent_Sandbox/"
rsync -az "$ROOT/artifacts/sweperf-regen-20261207/image/sweperf-django-11099-regen-traj.tar" \
  "root@${CP}:/root/artifacts/sweperf-django-11099-regen-traj.tar"

# Ensure substrate deploy scripts are current
ssh -o StrictHostKeyChecking=no "root@$CP" \
  'rsync -a /root/Agent_Sandbox/deploy/substrate/ /root/sandbox-platforms/substrate/deploy/substrate/ --exclude config.env --exclude .logs --exclude .state'

ssh -o StrictHostKeyChecking=no "root@$CP" bash -s <<'REMOTE'
set -euo pipefail
export PATH=/usr/local/go/bin:/root/go/bin:/usr/local/bin:$PATH
export KUBECONFIG=/etc/kubernetes/admin.conf
cd /root/sandbox-platforms/substrate

mapfile -t NODES < <(kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
CP_NODE=${NODES[0]}
WORKER_NODE=${NODES[1]:-}
CP_IP=$(kubectl get node "$CP_NODE" -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
[[ -n "$CP_IP" ]] || CP_IP=$(hostname -I | awk '{print $1}')

cat > deploy/substrate/config.env <<CFG
SUBSTRATE_REPO_ROOT=/root/sandbox-platforms/substrate
CONTROL_PLANE_HOST=$CP_NODE
CONTROL_PLANE_IP=$CP_IP
WORKER_HOSTS="$WORKER_NODE"
KUBECONFIG=/etc/kubernetes/admin.conf
KUBE_CONTEXT=kubernetes-admin@kubernetes
REGISTRY_ENDPOINT=${CP_IP}:5000
KO_REPOSITORY=${CP_IP}:5000/substrate
CONFIGURE_WORKERS_OVER_SSH=true
DATA_ROOT=/tmp/agent-substrate-data
POSTGRES_SIZE=20Gi
RUSTFS_SIZE=50Gi
SANDBOX_CLASSES=gvisor
ATENET_DATAPLANE=agentgateway
INSTALL_COUNTER_DEMO=true
VERIFY_ACTOR_LIFECYCLE=true
VERIFY_ACTOR_NAME=grid5000-counter-check
VERIFY_PROXY_PORT=18080
VERIFY_WORKER_PULL=false
VERIFY_CLEANUP_ACTOR=false
ROLLOUT_TIMEOUT=10m
CFG

bash deploy/substrate/01-configure-kubernetes.sh
bash deploy/substrate/02-deploy-infrastructure.sh
bash deploy/substrate/03-apply-source-patches.sh
bash deploy/substrate/04-deploy-substrate.sh
bash deploy/substrate/05-verify.sh

docker load -i /root/artifacts/sweperf-django-11099-regen-traj.tar
# Prefer the known unloaded image id if untagged
IMG=$(docker images --no-trunc --format '{{.ID}}' | head -1)
docker tag "$IMG" ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj
docker push ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj
DIGEST=$(docker image inspect ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj --format '{{index .RepoDigests 0}}')
echo "PUSHED $DIGEST"
# Keep digest pin in config; only rewrite host:port
python3 - <<PY
from pathlib import Path
import re
p = Path("/root/Agent_Sandbox/benchmark/configs/scenario_a_regen.yaml")
text = p.read_text()
text = re.sub(r"\d+\.\d+\.\d+\.\d+:5000", "${CP_IP}:5000", text)
p.write_text(text)
print(text)
PY

cd /root/Agent_Sandbox
export PYTHONPATH=/root/Agent_Sandbox
export KUBECONFIG=/etc/kubernetes/admin.conf
bash benchmark/scripts/run_controlled_matrix.sh validation
REMOTE

# Pull results home
mkdir -p "$ROOT/artifacts/sweperf-regen-20261207/results/controlled"
rsync -az "root@${CP}:/root/Agent_Sandbox/results/" \
  "$ROOT/artifacts/sweperf-regen-20261207/results/controlled/" || true
echo "[$(date -u +%H:%M:%SZ)] validation artifacts synced"
