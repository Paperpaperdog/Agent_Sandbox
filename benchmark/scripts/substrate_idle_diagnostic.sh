#!/usr/bin/env bash
# Substrate idle / explicit-suspend diagnostic wrapper (NOT the frozen Scenario A campaign).
#
# Modes:
#   plan       Print arms and required env (default)
#   dry-run    Validate imports + python -m help
#   live       Run arms locally on a host with kube access (requires DIAG_LIVE=1)
#   remote-live
#              Sync + run on a control-plane over SSH, then rsync preserve back
#
# Env:
#   DIAG_LIVE=1              required for live/remote-live
#   PRESERVE_DIR             durable frontend/NFS path (required for live)
#   DIAG_ARMS=A,B,C
#   IDLE_SHORT / IDLE_LONG   defaults 243 / 600
#   CONFIG                   default frozen GHCR yaml (read-only reference)
#   KUBECONFIG
#   DIAG_SSH_HOST / DIAG_SSH_KEY / DIAG_SSH_USER  for remote-live
#   DIAG_REMOTE_ROOT         default /root/Agent_Sandbox
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MODE=${1:-plan}
DIAG_LIVE=${DIAG_LIVE:-0}
DIAG_ARMS=${DIAG_ARMS:-A,B,C}
PRESERVE_DIR=${PRESERVE_DIR:-}
IDLE_SHORT=${IDLE_SHORT:-243}
IDLE_LONG=${IDLE_LONG:-600}
CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api.yaml}
DIAG_SSH_HOST=${DIAG_SSH_HOST:-}
DIAG_SSH_KEY=${DIAG_SSH_KEY:-}
DIAG_SSH_USER=${DIAG_SSH_USER:-root}
DIAG_REMOTE_ROOT=${DIAG_REMOTE_ROOT:-/root/Agent_Sandbox}
KUBECONFIG=${KUBECONFIG:-/etc/kubernetes/admin.conf}

say() { printf '%s %s\n' "$(date -Is)" "$*"; }

print_plan() {
  cat <<EOF
Substrate idle diagnostic
=========================
Repo: $ROOT
Config (read-only campaign pin): $CONFIG
Arms: $DIAG_ARMS
Short idle: ${IDLE_SHORT}s   Long idle: ${IDLE_LONG}s
PRESERVE_DIR: ${PRESERVE_DIR:-<set before live>}
KUBECONFIG: $KUBECONFIG

Arm A — minimal observation after pre-idle checkpoint (1-4)
Arm B — 5s lifecycle + worker-pod resource samples during idle
Arm C — explicit SuspendActor/ResumeActor (mechanism; NOT native-idle)

Each arm: acquire → replay 1-4 → checkpoint verify → idle/suspend →
post-idle verify → replay 5-8 → reclaim assert → write PRESERVE_DIR.

Live gate: DIAG_LIVE=1 + authorized reservation.
Remote: DIAG_SSH_HOST (+ optional DIAG_SSH_KEY).
Docs:
  research/weeks/week-06-07/scenario_a_substrate_idle_diagnostic_plan_2026-12-11.md
  research/weeks/week-06-07/scenario_a_substrate_accounting_2026-12-11.md
EOF
}

ssh_base() {
  local args=(-o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
  if [[ -n "$DIAG_SSH_KEY" ]]; then
    args+=(-i "$DIAG_SSH_KEY" -o IdentitiesOnly=yes)
  fi
  echo "${args[*]}"
}

require_live() {
  if [[ "$DIAG_LIVE" != "1" ]]; then
    say "refusing: set DIAG_LIVE=1 only with an authorized reservation"
    exit 2
  fi
  if [[ -z "$PRESERVE_DIR" ]]; then
    say "PRESERVE_DIR required"
    exit 2
  fi
  mkdir -p "$PRESERVE_DIR"
  export PYTHONPATH=${PYTHONPATH:-$ROOT}
  export KUBECONFIG
}

run_arm_local() {
  local arm=$1
  say "arm=$arm start (local)"
  PYTHONPATH="$ROOT" python3 -m benchmark.diagnostics.substrate_idle_diagnostic \
    --arm "$arm" \
    --config "$ROOT/$CONFIG" \
    --preserve-dir "$PRESERVE_DIR" \
    --idle-short "$IDLE_SHORT" \
    --idle-long "$IDLE_LONG" \
    --kubeconfig "$KUBECONFIG"
  say "arm=$arm done"
}

run_arms() {
  local arm
  print_plan | tee "$PRESERVE_DIR/plan.txt"
  {
    echo "git_sha=$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || true)"
    echo "started=$(date -Is)"
    echo "arms=$DIAG_ARMS"
    echo "config=$CONFIG"
  } | tee "$PRESERVE_DIR/meta.env"
  IFS=',' read -r -a arms <<<"$DIAG_ARMS"
  local failed=0
  for arm in "${arms[@]}"; do
    arm=$(echo "$arm" | tr -d '[:space:]')
    [[ -n "$arm" ]] || continue
    if ! run_arm_local "$arm"; then
      say "arm=$arm FAILED"
      failed=1
      # Continue other arms so preserve still gets partial evidence.
    fi
  done
  echo "finished=$(date -Is)" >>"$PRESERVE_DIR/meta.env"
  echo "failed=$failed" >>"$PRESERVE_DIR/meta.env"
  # Summarize
  python3 - <<PY | tee "$PRESERVE_DIR/summary.json"
import json
from pathlib import Path
root = Path("$PRESERVE_DIR")
rows = []
for p in sorted(root.glob("arm_*/report.json")):
    d = json.loads(p.read_text())
    rows.append({"arm": d.get("arm"), "ok": d.get("ok"), "file": str(p), "error": d.get("error")})
print(json.dumps({"arms": rows, "all_ok": all(r.get("ok") for r in rows) if rows else False}, indent=2))
PY
  [[ "$failed" -eq 0 ]]
}

sync_to_remote() {
  # shellcheck disable=SC2206
  local ssh_opts=($(ssh_base))
  say "rsync benchmark/ to ${DIAG_SSH_USER}@${DIAG_SSH_HOST}:${DIAG_REMOTE_ROOT}/benchmark/"
  rsync -az -e "ssh ${ssh_opts[*]}" \
    "$ROOT/benchmark/" "${DIAG_SSH_USER}@${DIAG_SSH_HOST}:${DIAG_REMOTE_ROOT}/benchmark/"
}

run_remote() {
  [[ -n "$DIAG_SSH_HOST" ]] || { say "DIAG_SSH_HOST required for remote-live"; exit 2; }
  require_live
  # shellcheck disable=SC2206
  local ssh_opts=($(ssh_base))
  local remote_preserve="/root/preserve/substrate_idle_diag_$(date -u +%Y%m%dT%H%M%SZ)"
  sync_to_remote
  say "remote preserve staging=$remote_preserve"
  # Propagate env explicitly into remote bash.
  ssh "${ssh_opts[@]}" "${DIAG_SSH_USER}@${DIAG_SSH_HOST}" \
    "export DIAG_LIVE=1 PRESERVE_DIR=$remote_preserve IDLE_SHORT=$IDLE_SHORT IDLE_LONG=$IDLE_LONG DIAG_ARMS='$DIAG_ARMS' CONFIG='$CONFIG' KUBECONFIG='$KUBECONFIG' PYTHONPATH=$DIAG_REMOTE_ROOT PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:\$PATH; mkdir -p \$PRESERVE_DIR; cd $DIAG_REMOTE_ROOT; bash benchmark/scripts/substrate_idle_diagnostic.sh live" \
    | tee "$PRESERVE_DIR/remote.console.log"
  say "rsync preserve back to $PRESERVE_DIR"
  rsync -az -e "ssh ${ssh_opts[*]}" \
    "${DIAG_SSH_USER}@${DIAG_SSH_HOST}:${remote_preserve}/" "$PRESERVE_DIR/"
  test -f "$PRESERVE_DIR/summary.json" || test -n "$(find "$PRESERVE_DIR" -name report.json | head -1)" || {
    say "preserve missing reports after rsync"
    exit 1
  }
  say "remote-live complete preserve=$PRESERVE_DIR"
}

case "$MODE" in
  plan|"")
    print_plan
    ;;
  dry-run)
    print_plan
    export PYTHONPATH="$ROOT"
    python3 -m benchmark.diagnostics.substrate_idle_diagnostic --help >/dev/null
    python3 - <<'PY'
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.diagnostics import substrate_idle_diagnostic as d
print("import_ok", SubstrateAdapter.name, d.run_arm.__name__)
PY
    say "dry-run OK"
    ;;
  live)
    require_live
    run_arms
    ;;
  remote-live)
    run_remote
    ;;
  *)
    echo "usage: $0 [plan|dry-run|live|remote-live]" >&2
    exit 2
    ;;
esac
