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
require_cmd python3

# Enforce Grid'5000 Usage Policy before submitting to OAR (Europe/Paris boundaries).
G5K_TIME_WINDOW="${G5K_TIME_WINDOW:-auto}"
G5K_AUTO_CLAMP_DAY="${G5K_AUTO_CLAMP_DAY:-1}"
G5K_USE_ADVANCE_RESERVATION="${G5K_USE_ADVANCE_RESERVATION:-0}"
if [[ -f "$ROOT/g5k_policy.py" ]]; then
  POLICY_OUT="$(G5K_AUTO_CLAMP_DAY="${G5K_AUTO_CLAMP_DAY}" python3 "$ROOT/g5k_policy.py" \
    --walltime "${G5K_WALLTIME}" \
    --job-type deploy \
    --window "${G5K_TIME_WINDOW}" \
    --shell)"
  eval "$POLICY_OUT"
  log "Grid'5000 policy OK: window=${G5K_TIME_WINDOW} walltime=${POLICY_WALLTIME} types=[${POLICY_OAR_TYPES}] (${POLICY_START_PARIS} -> ${POLICY_END_PARIS})"
else
  log "WARN: $ROOT/g5k_policy.py not found; skipping local policy check"
  POLICY_WALLTIME="${G5K_WALLTIME}"
  POLICY_WALLTIME_SECONDS="$(python3 -c 'p=[int(x) for x in "'"${G5K_WALLTIME}"'".split(":")]; print(p[0]*3600+(p[1]*60 if len(p)>1 else 0)+(p[2] if len(p)>2 else 0))')"
  POLICY_OAR_TYPES="-t deploy"
fi
log "Submitting deploy job: site=${G5K_SITE} cluster=${G5K_CLUSTER} nodes=${G5K_NODES} walltime=${POLICY_WALLTIME}"

OAR_TYPE_ARGS=()
# shellcheck disable=SC2206
OAR_TYPE_ARGS=(${POLICY_OAR_TYPES})

if [[ "${G5K_USE_ADVANCE_RESERVATION}" == "1" ]]; then
  JOB_ID="$(oarsub "${OAR_TYPE_ARGS[@]}" -l "{cluster='${G5K_CLUSTER}'}/host=${G5K_NODES},walltime=${POLICY_WALLTIME}" -r now \
    | awk -F= '/OAR_JOB_ID/ {print $2}' | tr -d '[:space:]')"
else
  JOB_ID="$(oarsub "${OAR_TYPE_ARGS[@]}" -l "{cluster='${G5K_CLUSTER}'}/host=${G5K_NODES},walltime=${POLICY_WALLTIME}" "sleep ${POLICY_WALLTIME_SECONDS}" \
    | awk -F= '/OAR_JOB_ID/ {print $2}' | tr -d '[:space:]')"
fi
[[ -n "$JOB_ID" ]] || die "oarsub did not return OAR_JOB_ID"
echo "$JOB_ID" >"${ROOT_DIR}/oar_job_id"
export OAR_JOB_ID="$JOB_ID"
log "OAR_JOB_ID=$JOB_ID (waiting for Scheduled/Running)"
if command -v usagepolicycheck >/dev/null 2>&1; then
  usagepolicycheck -t || true
fi

for i in $(seq 1 120); do
  state="$(oarstat -j "$JOB_ID" -f 2>/dev/null | awk -F' = ' '$1 ~ /^[[:space:]]*state$/ {print $2; exit}' || true)"
  log "job state=${state:-?} (${i}/120)"
  [[ "$state" == "Running" ]] && break
  if [[ "$state" == "Error" || "$state" == "Terminated" ]]; then
    oarstat -j "$JOB_ID" -f | grep -iE 'state|message|events' || true
    die "job $JOB_ID entered state=${state}"
  fi
  sleep 10
done
[[ "${state:-}" == "Running" ]] || die "job $JOB_ID not Running"

mapfile -t NODES < <(oarstat -j "$JOB_ID" -p 2>/dev/null | tr ' ' '\n' | grep -E '\.grid5000\.fr$' || true)
if [[ ${#NODES[@]} -eq 0 ]]; then
  # fallback: host list from oarstat -f (Rennes uses '+' separators)
  mapfile -t NODES < <(oarstat -j "$JOB_ID" -f | awk -F' = ' '/assigned_hostnames/ {print $2}' | tr '+, ' '\n' | grep -E '\.grid5000\.fr$' || true)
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
echo "  # When finished, always release nodes immediately: oardel $JOB_ID"
