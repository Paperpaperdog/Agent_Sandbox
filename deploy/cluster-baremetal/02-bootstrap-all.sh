#!/usr/bin/env bash
# Copy and run per-node bootstrap on every reserved host (as root via OAR SSH).
# Run on the frontend after 01-reserve-and-kadeploy.sh.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"

resolve_nodes
[[ -n "${OAR_JOB_ID:-}" ]] || die "export OAR_JOB_ID=<id> (from 01 or oarstat)"

BOOT="${ROOT_DIR}/cluster-baremetal/02-bootstrap-node.sh"
[[ -x "$BOOT" ]] || die "missing $BOOT"

for host in "${NODES[@]}"; do
  log "bootstrap $host"
  scp -o StrictHostKeyChecking=no "$BOOT" "root@${host}:/root/02-bootstrap-node.sh"
  ssh_root "$host" "env K8S_PATCH=${K8S_PATCH} XFS_DEVICE=${XFS_DEVICE} FSB_MOUNT=${FSB_MOUNT} bash /root/02-bootstrap-node.sh"
done

log "All nodes bootstrapped. Next: bash cluster-baremetal/03-init-cluster.sh"
