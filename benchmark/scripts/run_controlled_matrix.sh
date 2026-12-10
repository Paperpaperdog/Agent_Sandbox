#!/usr/bin/env bash
# Sequential Scenario A controlled matrix on one reservation.
# Usage:
#   CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
#     ./benchmark/scripts/run_controlled_matrix.sh validation
#   CONFIG=... OUT_ROOT=results/pilot ./benchmark/scripts/run_controlled_matrix.sh pilot 5
#
# After each session, results are rsync'd to PRESERVE_DIR (if set) so walltime
# cannot wipe the only copy.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export KUBECONFIG=${KUBECONFIG:-/etc/kubernetes/admin.conf}

PHASE=${1:-validation}
REPEATS=${2:-1}
if [[ "$PHASE" == "pilot" && $# -lt 2 ]]; then
  REPEATS=5
fi

CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api.yaml}
OUT_ROOT=${OUT_ROOT:-results/controlled_$(date -u +%Y%m%dT%H%M%SZ)}
PRESERVE_DIR=${PRESERVE_DIR:-}
mkdir -p "$OUT_ROOT"

python3 - <<PY
import json, os, platform, subprocess, time
from pathlib import Path
out = Path("$OUT_ROOT")
meta = {
  "phase": "$PHASE",
  "repeats": int("$REPEATS"),
  "config": "$CONFIG",
  "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "hostname": platform.node(),
  "kubeconfig": os.environ.get("KUBECONFIG"),
  "preserve_dir": "$PRESERVE_DIR" or None,
  "platforms": ["native_pod", "substrate", "agent_sandbox"],
}
try:
  ver = subprocess.check_output(["kubectl","version","-o","json"], text=True)
  meta["kubectl_version_json"] = ver[:2000]
except Exception as exc:
  meta["kubectl_version_error"] = str(exc)
(out / "matrix_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
print(json.dumps(meta, indent=2))
PY

preserve_session() {
  local dir=$1
  [[ -n "$PRESERVE_DIR" ]] || return 0
  mkdir -p "$PRESERVE_DIR"
  # Copy session dir + console + exit code as soon as each run finishes.
  rsync -a "$dir" "$dir.console.log" "$dir.exit_code" "$PRESERVE_DIR/" 2>/dev/null || \
    cp -a "$dir" "$dir.console.log" "$dir.exit_code" "$PRESERVE_DIR/" 2>/dev/null || true
}

run_one() {
  local platform=$1 mode=$2 session=$3
  local dir="$OUT_ROOT/${platform}_${mode}_s${session}"
  echo "=== $(date -u +%H:%M:%S)Z START $platform $mode session=$session -> $dir ==="
  # Do not overlap platforms: caller runs sequentially.
  set +e
  python3 -m benchmark.run \
    --platform "$platform" \
    --mode "$mode" \
    --workload-variant regen \
    --config "$CONFIG" \
    --run-dir "$dir" \
    ${KUBECONFIG:+--kubeconfig "$KUBECONFIG"} \
    >"$dir.console.log" 2>&1
  local rc=$?
  set -e
  echo "=== $(date -u +%H:%M:%S)Z END $platform $mode session=$session rc=$rc ==="
  echo "$rc" >"$dir.exit_code"
  preserve_session "$dir"
  return 0  # continue matrix; failures preserved on disk
}

COMBOS=(
  "native_pod reference"
  "native_pod idle"
  "substrate reference"
  "substrate idle"
  "agent_sandbox reference"
  "agent_sandbox idle"
)

for ((s=1; s<=REPEATS; s++)); do
  for combo in "${COMBOS[@]}"; do
    set -- $combo
    run_one "$1" "$2" "$s"
  done
done

python3 - <<PY
import json, time
from pathlib import Path
root = Path("$OUT_ROOT")
rows = []
for p in sorted(root.glob("*")):
  if p.suffix == ".log" or p.name.endswith(".exit_code") or p.name in ("matrix_meta.json", "matrix_report.json"):
    continue
  if not p.is_dir():
    continue
  summary = p / "summary.json"
  exit_f = Path(str(p) + ".exit_code")
  row = {"run_dir": str(p), "exit_code": int(exit_f.read_text()) if exit_f.exists() else None}
  if summary.exists():
    row["summary"] = json.loads(summary.read_text())
  rows.append(row)
report = {
  "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "runs": rows,
  "successes": sum(1 for r in rows if r.get("exit_code") == 0),
  "failures": sum(1 for r in rows if r.get("exit_code") not in (0, None)),
}
(root / "matrix_report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
PY

if [[ -n "$PRESERVE_DIR" ]]; then
  mkdir -p "$PRESERVE_DIR"
  cp -a "$OUT_ROOT/matrix_meta.json" "$OUT_ROOT/matrix_report.json" "$PRESERVE_DIR/" 2>/dev/null || true
fi
