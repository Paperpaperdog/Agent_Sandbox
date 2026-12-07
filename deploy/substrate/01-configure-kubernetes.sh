#!/usr/bin/env bash

set -o errexit
set -o nounset
set -o pipefail

# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

manifest=/etc/kubernetes/manifests/kube-apiserver.yaml
kubelet_config=/var/lib/kubelet/config.yaml

api_ready() {
  local resources
  kubectl get --raw=/readyz >/dev/null 2>&1 || return 1
  resources=$(kubectl api-resources --api-group=certificates.k8s.io -o name 2>/dev/null) || return 1
  grep -qx 'clustertrustbundles.certificates.k8s.io' <<<"$resources" &&
    grep -qx 'podcertificaterequests.certificates.k8s.io' <<<"$resources"
}

configure_kubelet_feature_gates() {
  local node=$1
  local remote_tmp=/tmp/kubelet.config.rendered.yaml
  local local_src local_dst stamp
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  require_command python3

  if [[ "$node" == "$CONTROL_PLANE_HOST" ]] || [[ "$node" == "$(hostname -f)" ]] || [[ "$node" == "$(hostname)" ]]; then
    [[ -f "$kubelet_config" ]] || die "missing kubelet config on $node: $kubelet_config"
    cp -a "$kubelet_config" "$STATE_DIR/kubelet.config.yaml.$node.$stamp"
    local_dst=$(mktemp)
    python3 "$DEPLOY_DIR/tools/render-kubelet-config.py" "$kubelet_config" "$local_dst" ||
      die "could not merge kubelet feature gates on $node"
    if cmp -s "$kubelet_config" "$local_dst"; then
      log "kubelet certificate feature gates already present on $node"
      rm -f "$local_dst"
      return 0
    fi
    install -m 0644 "$local_dst" "$kubelet_config"
    rm -f "$local_dst"
    systemctl restart kubelet
    systemctl is-active --quiet kubelet || die "kubelet failed to restart on $node"
    log "kubelet certificate feature gates enabled on $node"
    return 0
  fi

  [[ "${CONFIGURE_WORKERS_OVER_SSH:-false}" == true ]] ||
    die "worker $node needs kubelet certificate feature gates; set CONFIGURE_WORKERS_OVER_SSH=true or pre-configure workers"

  local_src=$(mktemp)
  local_dst=$(mktemp)
  run_on_node "$node" cat "$kubelet_config" >"$local_src" ||
    die "could not read kubelet config from $node"
  cp -a "$local_src" "$STATE_DIR/kubelet.config.yaml.$node.$stamp"
  python3 "$DEPLOY_DIR/tools/render-kubelet-config.py" "$local_src" "$local_dst" ||
    die "could not merge kubelet feature gates for $node"
  if cmp -s "$local_src" "$local_dst"; then
    log "kubelet certificate feature gates already present on $node"
    rm -f "$local_src" "$local_dst"
    return 0
  fi
  scp \
    -o BatchMode=yes \
    -o ConnectTimeout=15 \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "$local_dst" "root@$node:$remote_tmp"
  # Pass a single remote shell string; nested bash -c quoting previously dropped paths.
  ssh \
    -o BatchMode=yes \
    -o ConnectTimeout=15 \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "root@$node" \
    "install -m 0644 ${remote_tmp} ${kubelet_config} && systemctl restart kubelet && systemctl is-active --quiet kubelet" ||
    die "kubelet failed to restart on $node after feature-gate update"
  rm -f "$local_src" "$local_dst"
  log "kubelet certificate feature gates enabled on $node"
}

# The Grid'5000 kubeadm playbook currently targets Kubernetes v1.36.2.
# Fail closed for older versions instead of injecting incompatible alpha flags.
minor=$(kubectl version -o json | jq -r '.serverVersion.minor | sub("[^0-9].*$"; "")')
[[ "$minor" =~ ^[0-9]+$ ]] || die "could not determine Kubernetes server minor version"
(( 10#$minor >= 35 )) ||
  die "Kubernetes v1.$minor needs version-specific certificate API settings (this script supports v1.35+)"

require_command python3

# Projected ClusterTrustBundle / PodCertificate volumes need matching kubelet
# feature gates on every node that may schedule Substrate workloads.
configure_kubelet_feature_gates "$CONTROL_PLANE_HOST"
if [[ "${CONFIGURE_WORKERS_OVER_SSH:-false}" == true ]]; then
  for node in $WORKER_HOSTS; do
    configure_kubelet_feature_gates "$node"
  done
else
  log "worker kubelet feature gates assumed pre-provisioned (CONFIGURE_WORKERS_OVER_SSH=false)"
fi

if api_ready; then
  log "both ClusterTrustBundle and PodCertificateRequest APIs are served"
  exit 0
fi

[[ -f "$manifest" ]] || die "missing static Pod manifest: $manifest"
backup="$STATE_DIR/kube-apiserver.yaml.$(date -u +%Y%m%dT%H%M%SZ)"
cp -a "$manifest" "$backup"

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
python3 "$DEPLOY_DIR/tools/render-apiserver.py" "$manifest" "$tmp" ||
  die "could not safely merge kube-apiserver flags; original manifest unchanged"

if cmp -s "$manifest" "$tmp"; then
  die "certificate APIs are unavailable despite already configured flags; check kube-apiserver and kubelet logs"
fi

# Atomic replacement triggers the static-Pod restart; original remains backed up.
install -m 0600 "$tmp" "$manifest"
log "waiting for certificate APIs after kube-apiserver restart"
for _ in $(seq 1 60); do
  if api_ready; then
    log "both certificate APIs are ready; backup: $backup"
    exit 0
  fi
  sleep 2
done

log "certificate APIs did not become ready; restoring $backup"
cp -a "$backup" "$manifest"
for _ in $(seq 1 60); do
  if kubectl get --raw=/readyz >/dev/null 2>&1; then
    die "certificate API enablement failed; kube-apiserver manifest rolled back to $backup"
  fi
  sleep 2
done

die "certificate API enablement failed; kube-apiserver did not recover after rollback ($backup)"
