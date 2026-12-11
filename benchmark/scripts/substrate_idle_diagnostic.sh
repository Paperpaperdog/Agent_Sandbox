#!/usr/bin/env bash
# Substrate native-idle diagnostic helper (separate from frozen Scenario A campaign).
# Default: print plan only. Live arms require DIAG_LIVE=1 and an authorized cluster.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MODE=${1:-plan}
DIAG_LIVE=${DIAG_LIVE:-0}
DIAG_ARMS=${DIAG_ARMS:-A,B,C}
PRESERVE_DIR=${PRESERVE_DIR:-}
IDLE_SHORT=${IDLE_SHORT:-243}
IDLE_LONG=${IDLE_LONG:-600}
CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api.yaml}

say() { printf '%s %s\n' "$(date -Is)" "$*"; }

print_plan() {
  cat <<EOF
Substrate idle diagnostic (offline plan)
========================================
Repo: $ROOT
Config reference (read-only campaign pin): $CONFIG
Arms: $DIAG_ARMS
Short idle: ${IDLE_SHORT}s   Long idle: ${IDLE_LONG}s
PRESERVE_DIR: ${PRESERVE_DIR:-<set before live>}

Arm A — minimal observation (no 5s poll storm)
Arm B — Scenario-A-like 5s lifecycle + worker cgroup samples
Arm C — explicit SuspendActor / ResumeActor positive control (NOT native-idle)

Live gate: DIAG_LIVE=1 plus authorized reservation/kube access.
Docs: research/weeks/week-06-07/scenario_a_substrate_idle_diagnostic_plan_2026-12-11.md
EOF
}

require_live() {
  if [[ "$DIAG_LIVE" != "1" ]]; then
    say "refusing live diagnostics: set DIAG_LIVE=1 only with an authorized reservation"
    exit 2
  fi
  if [[ -z "${PRESERVE_DIR}" ]]; then
    say "PRESERVE_DIR required for live diagnostics"
    exit 2
  fi
  mkdir -p "$PRESERVE_DIR"
  export KUBECONFIG=${KUBECONFIG:-/etc/kubernetes/admin.conf}
  export PYTHONPATH=${PYTHONPATH:-$ROOT}
  test -f "$KUBECONFIG" || { say "missing KUBECONFIG=$KUBECONFIG"; exit 2; }
}

run_python_arm() {
  local arm=$1
  say "arm=$arm start"
  python3 - <<PY
import json, os, time
from pathlib import Path
import yaml
from benchmark.adapters.substrate import SubstrateAdapter

arm = "$arm"
root = Path("$ROOT")
preserve = Path("$PRESERVE_DIR") / f"arm_{arm}"
preserve.mkdir(parents=True, exist_ok=True)
cfg = yaml.safe_load((root / "$CONFIG").read_text()) or {}
wl = cfg.get("workload") or {}
image = wl["image"]
adapter = SubstrateAdapter(
    image=image,
    digest_label=str(wl.get("provenance_label") or cfg.get("provenance_label") or "diag"),
    kubeconfig=os.environ.get("KUBECONFIG"),
    allow_auto_resume_sandbox=False,
)
handle = adapter.acquire({
    "image": image,
    "trace_sha256": wl.get("trace_sha256"),
    "resources": cfg.get("resources") or {},
    "container_command": wl.get("container_command"),
})
report = {
    "arm": arm,
    "actor": handle.meta.get("actor"),
    "actor_uid": handle.meta.get("actor_uid"),
    "native_idle_policy": handle.meta.get("native_idle_policy"),
    "accounting_boundary": handle.meta.get("resource_accounting_boundary"),
    "observations": [],
}

def snap(tag: str):
    life = adapter.observe_lifecycle(handle)
    sample = adapter.sample_resources(handle) if arm == "B" else {"skipped": True}
    row = {"tag": tag, "t_wall": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "lifecycle": life, "resources": sample}
    report["observations"].append(row)
    print(json.dumps(row))

try:
    adapter.pause_transport()
    snap("t0_after_pause")
    if arm == "C":
        detail = adapter.suspend_sandbox(handle)
        report["suspend"] = detail
        snap("after_explicit_suspend")
        resume = adapter.resume_sandbox(handle)
        report["resume"] = resume
        snap("after_explicit_resume")
    elif arm == "A":
        short = float("$IDLE_SHORT")
        long = float("$IDLE_LONG")
        time.sleep(short / 2.0)
        snap("mid_short")
        time.sleep(short / 2.0)
        snap("end_short")
        time.sleep(long)
        snap("end_long")
    elif arm == "B":
        deadline = time.monotonic() + float("$IDLE_SHORT")
        while time.monotonic() < deadline:
            snap("poll")
            time.sleep(5.0)
        snap("end_short")
    else:
        raise SystemExit(f"unknown arm {arm}")
    report["ok"] = True
except Exception as exc:
    report["ok"] = False
    report["error"] = str(exc)
    raise
finally:
    try:
        report["cleanup"] = adapter.release_with_reclaim(handle)
    except Exception as cleanup_exc:  # noqa: BLE001
        report["cleanup"] = {"error": str(cleanup_exc)}
    (preserve / "report.json").write_text(json.dumps(report, indent=2) + "\\n")
    print("WROTE", preserve / "report.json")
PY
  say "arm=$arm done"
}

case "$MODE" in
  plan|"")
    print_plan
    ;;
  dry-run)
    print_plan
    say "dry-run: checking python imports"
    PYTHONPATH="$ROOT" python3 - <<'PY'
from benchmark.adapters.substrate import SubstrateAdapter
print("import_ok", SubstrateAdapter.name)
PY
    ;;
  live)
    require_live
    print_plan | tee "$PRESERVE_DIR/plan.txt"
    IFS=',' read -r -a arms <<<"$DIAG_ARMS"
    for arm in "${arms[@]}"; do
      arm=$(echo "$arm" | tr -d '[:space:]')
      [[ -n "$arm" ]] || continue
      run_python_arm "$arm"
    done
    say "all arms complete preserve=$PRESERVE_DIR"
    ;;
  *)
    echo "usage: $0 [plan|dry-run|live]" >&2
    exit 2
    ;;
esac
