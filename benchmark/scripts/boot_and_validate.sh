#!/usr/bin/env bash
# After EnOSlib 01-deploy finishes: Substrate deploy, image load, validation matrix.
set -euo pipefail
ROOT=/home/bjin/Agent_Sandbox
LOG=/tmp/scenario-a-boot-validate.log
exec > >(tee -a "$LOG") 2>&1

echo "=== boot_and_validate start $(date -u) ==="
CP=$(head -1 "$ROOT/deploy/cluster-enoslib/cp_node_list")
echo "CP=$CP"
export KUBECONFIG=/etc/kubernetes/admin.conf

ssh -o StrictHostKeyChecking=no "root@$CP" "kubectl get nodes"

# Sync code + archive image to CP
rsync -az --delete \
  --exclude '.git' --exclude 'artifacts/**/image/*.tar' --exclude 'results' \
  "$ROOT/" "root@$CP:/root/Agent_Sandbox/"
# Image tar is large; copy if missing on CP
ssh -o StrictHostKeyChecking=no "root@$CP" bash -s <<EOF
set -euo pipefail
mkdir -p /root/artifacts
if [[ ! -f /root/artifacts/sweperf-django-11099-regen-traj.tar ]]; then
  echo "copying OCI tar..."
fi
EOF
rsync -az "$ROOT/artifacts/sweperf-regen-20261207/image/sweperf-django-11099-regen-traj.tar" \
  "root@$CP:/root/artifacts/sweperf-django-11099-regen-traj.tar"

# Substrate deploy tree (already under Agent_Sandbox/deploy/substrate synced via rsync if present in substrate checkout)
# Prefer existing /root/sandbox-platforms/substrate with synced deploy scripts
ssh -o StrictHostKeyChecking=no "root@$CP" bash -s <<'EOF'
set -euo pipefail
export PATH=/usr/local/go/bin:/root/go/bin:/usr/local/bin:$PATH
export KUBECONFIG=/etc/kubernetes/admin.conf

# Sync deploy scripts into substrate checkout
if [[ -d /root/sandbox-platforms/substrate ]]; then
  rsync -a /root/Agent_Sandbox/deploy/substrate/ /root/sandbox-platforms/substrate/deploy/substrate/ \
    --exclude config.env --exclude .logs --exclude .state
fi
cd /root/sandbox-platforms/substrate
# Write config.env for this reservation
CP_IP=$(hostname -I | awk '{print $1}')
CP_HOST=$(hostname)
WORKER=$(kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' | grep -v "$(hostname)" | head -1 || true)
# Prefer InternalIP hostnames from nodes
mapfile -t NODES < <(kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
CP_NODE=${NODES[0]}
WORKER_NODE=${NODES[1]:-}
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

# 01 configure CTB/kubelet if needed
bash deploy/substrate/01-configure-kubernetes.sh || true
bash deploy/substrate/02-deploy-infrastructure.sh
bash deploy/substrate/03-apply-source-patches.sh
bash deploy/substrate/04-deploy-substrate.sh
bash deploy/substrate/05-verify.sh

# Load + push regen image
docker load -i /root/artifacts/sweperf-django-11099-regen-traj.tar
IMG_ID=$(docker images -q --no-trunc | head -1)
docker tag "$IMG_ID" ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj
# Also tag expected digest repo name
docker tag "$IMG_ID" ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj
docker push ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj
curl -s http://${CP_IP}:5000/v2/scenario-a/sweperf-django-11099/tags/list; echo
docker image inspect ${CP_IP}:5000/scenario-a/sweperf-django-11099:regen-traj --format '{{json .RepoDigests}}'; echo

# Update regen config image host if IP changed
python3 - <<PY
from pathlib import Path
p=Path('/root/Agent_Sandbox/benchmark/configs/scenario_a_regen.yaml')
text=p.read_text()
import re
text2=re.sub(r'\d+\.\d+\.\d+\.\d+:5000', '${CP_IP}:5000', text)
p.write_text(text2)
print(p.read_text())
PY

cd /root/Agent_Sandbox
export PYTHONPATH=/root/Agent_Sandbox
OUT=results/controlled_validation_\$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "\$OUT"
bash benchmark/scripts/run_controlled_matrix.sh validation
# Copy matrix out is done from frennes via later rsync
echo "=== validation matrix finished \$(date -u) ==="
EOF

echo "=== boot_and_validate end $(date -u) ==="
