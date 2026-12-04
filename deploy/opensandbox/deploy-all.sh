#!/usr/bin/env bash
# OpenSandbox + Fast Sandbox path:
#   frontend — cluster-baremetal 01..03
#   control  — install-fsb + artifact store + pool + smoke
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
# shellcheck disable=SC1091
source "${ROOT}/lib.sh"

MODE="${1:-}"
case "$MODE" in
  frontend)
    bash "${ROOT}/cluster-baremetal/01-reserve-and-kadeploy.sh"
    export OAR_JOB_ID="$(cat "${ROOT}/cluster-baremetal/oar_job_id" 2>/dev/null || cat "${ROOT}/oar_job_id")"
    bash "${ROOT}/cluster-baremetal/02-bootstrap-all.sh"
    bash "${ROOT}/cluster-baremetal/03-init-cluster.sh"
    resolve_nodes
    log "Frontend stages done. Sync deploy/ to CP and run control stages:"
    echo "  scp -r ${ROOT} root@${CONTROL_PLANE}:/root/deploy"
    echo "  ssh root@${CONTROL_PLANE} 'cd /root/deploy/opensandbox && bash deploy-all.sh control'"
    ;;
  control)
    ensure_kubeconfig
    bash "${HERE}/install-fsb.sh"
    bash "${HERE}/setup-artifact-store.sh"
    bash "${HERE}/apply-sandbox-pool.sh"
    bash "${HERE}/smoke-fsb.sh"
    log "Control stages done (OpenSandbox + Fast Sandbox e2e smoke)."
    ;;
  *)
    cat <<USAGE
Usage: bash deploy-all.sh <frontend|control>

  frontend  — reserve, kadeploy, bootstrap, kubeadm+Cilium (site frontend)
  control   — OpenSandbox+FSB Helm, RustFS, Pool, smoke (control plane)

See ../TUTORIAL.md and ./TUTORIAL.md
USAGE
    exit 1
    ;;
esac
