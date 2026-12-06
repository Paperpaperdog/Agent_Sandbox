#!/usr/bin/env bash
# kubeadm init on CONTROL_PLANE, join workers, install Cilium.
# Run on the frontend after 02-bootstrap-all.sh (needs OAR_JOB_ID).
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"

resolve_nodes
[[ -n "${OAR_JOB_ID:-}" ]] || die "export OAR_JOB_ID=<id>"

CP="$CONTROL_PLANE"
log "control-plane=$CP workers=${WORKERS[*]:-<none>}"

ssh_root "$CP" bash -s <<REMOTE
set -euo pipefail
export PATH=/usr/local/bin:\$PATH
if [[ ! -f /etc/kubernetes/admin.conf ]]; then
  kubeadm init --kubernetes-version=${K8S_PATCH} --pod-network-cidr=${POD_CIDR} --cri-socket=unix:///run/containerd/containerd.sock
fi
mkdir -p \$HOME/.kube
cp -f /etc/kubernetes/admin.conf \$HOME/.kube/config
export KUBECONFIG=/etc/kubernetes/admin.conf
# untaint so CP can schedule fastlets / builders
kubectl taint nodes --all node-role.kubernetes.io/control-plane- 2>/dev/null || true
kubeadm token create --print-join-command >/root/join.sh
chmod +x /root/join.sh
REMOTE

JOIN_CMD="$(ssh_root "$CP" 'cat /root/join.sh')"
for w in "${WORKERS[@]:-}"; do
  [[ -n "$w" ]] || continue
  log "joining $w"
  ssh_root "$w" "export PATH=/usr/local/bin:\$PATH; ${JOIN_CMD}"
done

log "Installing Cilium ${CILIUM_VERSION}"
ssh_root "$CP" bash -s <<REMOTE
set -euo pipefail
export KUBECONFIG=/etc/kubernetes/admin.conf
export PATH=/usr/local/bin:\$PATH
if ! command -v cilium >/dev/null 2>&1; then
  CILIUM_CLI_VERSION=\$(curl -s https://raw.githubusercontent.com/cilium/cilium-cli/main/stable.txt)
  curl -L --fail --remote-name-all \\
    "https://github.com/cilium/cilium-cli/releases/download/\${CILIUM_CLI_VERSION}/cilium-linux-amd64.tar.gz{,.sha256sum}"
  sha256sum --check cilium-linux-amd64.tar.gz.sha256sum
  tar xzvfC cilium-linux-amd64.tar.gz /usr/local/bin
  rm -f cilium-linux-amd64.tar.gz{,.sha256sum}
fi
cilium install --version ${CILIUM_VERSION} --set cni.binPath=/opt/cni/bin || \\
  cilium upgrade --version ${CILIUM_VERSION} --set cni.binPath=/opt/cni/bin || true
cilium status --wait --wait-duration 5m || true
kubectl wait --for=condition=Ready nodes --all --timeout=300s
kubectl get nodes -o wide
REMOTE

log "Cluster Ready. Copy kubeconfig tip:"
echo "  ssh root@${CP}  # then: export KUBECONFIG=/etc/kubernetes/admin.conf"
echo "Next on control plane: bash ../opensandbox/install-fsb.sh"
echo "(or: bash ../opensandbox/deploy-all.sh — scp deploy/ onto the CP first)"
