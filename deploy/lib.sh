#!/usr/bin/env bash
# Shared helpers for deploy/ (cluster + platforms).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

load_config() {
  if [[ -f "${ROOT_DIR}/config.env" ]]; then
    # shellcheck disable=SC1091
    source "${ROOT_DIR}/config.env"
  elif [[ -f "${ROOT_DIR}/config.env.example" ]]; then
    # shellcheck disable=SC1091
    source "${ROOT_DIR}/config.env.example"
  fi
}

log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "missing command: $1"
}

resolve_nodes() {
  if [[ -n "${ALL_NODES:-}" ]]; then
    # shellcheck disable=SC2206
    NODES=(${ALL_NODES})
  elif [[ -n "${CONTROL_PLANE:-}" ]]; then
    NODES=("${CONTROL_PLANE}")
    if [[ -n "${WORKERS:-}" ]]; then
      # shellcheck disable=SC2206
      NODES+=(${WORKERS})
    fi
  elif [[ -f "${ROOT_DIR}/all_node_list" ]]; then
    mapfile -t NODES < <(grep -v '^[[:space:]]*$' "${ROOT_DIR}/all_node_list")
  else
    die "Set ALL_NODES or CONTROL_PLANE(+WORKERS), or write all_node_list"
  fi
  [[ ${#NODES[@]} -ge 1 ]] || die "no nodes configured"
  CONTROL_PLANE="${NODES[0]}"
  WORKERS=("${NODES[@]:1}")
}

ssh_root() {
  local host="$1"
  shift
  ssh -o StrictHostKeyChecking=no -o BatchMode=yes "root@${host}" "$@"
}

ensure_kubeconfig() {
  export KUBECONFIG="${KUBECONFIG:-/etc/kubernetes/admin.conf}"
  [[ -f "$KUBECONFIG" ]] || die "KUBECONFIG not found: $KUBECONFIG (run on control plane)"
}

api_key_from_cm() {
  python3 - <<'PY'
import re, subprocess
cm = subprocess.check_output(
    ["kubectl", "get", "cm", "opensandbox-server-config", "-n", "opensandbox-system",
     "-o", r"jsonpath={.data.config\.toml}"],
    text=True,
)
m = re.search(r'api_key\s*=\s*"([^"]*)"', cm)
if not m or not m.group(1):
    raise SystemExit("api_key missing in opensandbox-server-config")
print(m.group(1))
PY
}

wait_pool_ready() {
  local ns="$1" name="$2" tries="${3:-60}"
  local i ready phase
  for i in $(seq 1 "$tries"); do
    ready="$(kubectl get pods -n "$ns" -l app=sandbox-fastlet --no-headers 2>/dev/null \
      | awk '$2 ~ /^[23]\// {c++} END{print c+0}')"
    phase="$(kubectl get sandboxpool "$name" -n "$ns" \
      -o jsonpath='{.status.conditions[?(@.type=="RuntimeReady")].status}' 2>/dev/null || true)"
    log "pool wait ${i}/${tries}: ready_pods=${ready} RuntimeReady=${phase:-?}"
    if [[ "${ready}" -ge 1 && "${phase}" == "True" ]]; then
      return 0
    fi
    sleep 5
  done
  kubectl get sandboxpool "$name" -n "$ns" -o yaml | sed -n '/^status:/,$p' || true
  kubectl get pods -n "$ns" -o wide || true
  die "SandboxPool ${ns}/${name} not Ready"
}

load_config
