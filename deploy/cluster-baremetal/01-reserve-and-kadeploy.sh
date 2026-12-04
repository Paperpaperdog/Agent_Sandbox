#!/usr/bin/env bash
# Frontend helper: reserve a deploy job and kadeploy Debian.
# Run on a Grid'5000 site frontend (e.g. frennes), NOT on the nodes.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"

require_cmd oarsub
require_cmd kadeploy3

log "Submitting deploy job: site=${G5K_SITE} cluster=${G5K_CLUSTER} nodes=${G5K_NODES} walltime=${G5K_WALLTIME}"
JOB_ID="$(oarsub -t deploy -l "{cluster='${G5K_CLUSTER}'}/host=${G5K_NODES},walltime=${G5K_WALLTIME}" -r now \
  | awk -F= '/OAR_JOB_ID/ {print $2}' | tr -d '[:space:]')"
[[ -n "$JOB_ID" ]] || die "oarsub did not return OAR_JOB_ID"
echo "$JOB_ID" >"${ROOT_DIR}/oar_job_id"
export OAR_JOB_ID="$JOB_ID"
log "OAR_JOB_ID=$JOB_ID (waiting for Scheduled/Running)"

for i in $(seq 1 120); do
  state="$(oarstat -j "$JOB_ID" -f 2>/dev/null | awk -F' = ' '/state/ {print $2; exit}' || true)"
  log "job state=${state:-?} (${i}/120)"
  [[ "$state" == "Running" ]] && break
  sleep 10
done
[[ "${state:-}" == "Running" ]] || die "job $JOB_ID not Running"

mapfile -t NODES < <(oarstat -j "$JOB_ID" -p 2>/dev/null | tr ' ' '\n' | grep -E '\.grid5000\.fr$' || true)
if [[ ${#NODES[@]} -eq 0 ]]; then
  # fallback: host list from oarstat -f
  mapfile -t NODES < <(oarstat -j "$JOB_ID" -f | awk -F' = ' '/assigned_hostnames/ {gsub(/,/," ",$2); print $2}' | tr ' ' '\n' | grep .)
fi
[[ ${#NODES[@]} -ge 1 ]] || die "could not resolve assigned hostnames for job $JOB_ID"
printf '%s\n' "${NODES[@]}" >"${ROOT_DIR}/all_node_list"
printf '%s\n' "${NODES[0]}" >"${ROOT_DIR}/cp_node_list"
log "nodes:"; cat "${ROOT_DIR}/all_node_list"

log "kadeploy ${G5K_IMAGE} on job nodes"
kadeploy3 -f "${ROOT_DIR}/all_node_list" -e "${G5K_IMAGE}" -k

log "Done. Next (from frontend, with OAR_JOB_ID=$JOB_ID):"
echo "  export OAR_JOB_ID=$JOB_ID"
echo "  bash cluster-baremetal/02-bootstrap-all.sh"
echo "  bash cluster-baremetal/03-init-cluster.sh"
