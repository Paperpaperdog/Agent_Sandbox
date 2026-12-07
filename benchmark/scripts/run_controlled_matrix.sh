#!/usr/bin/env bash
# Sequential Scenario A controlled matrix on one reservation.
# Usage:
#   ./benchmark/scripts/run_controlled_matrix.sh validation
#   ./benchmark/scripts/run_controlled_matrix.sh pilot 5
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

CONFIG=${CONFIG:-benchmark/configs/scenario_a_regen.yaml}
OUT_ROOT=${OUT_ROOT:-results/controlled_$(date -u +%Y%m%dT%H%M%SZ)}
mkdir -p "$OUT_ROOT"
META="$OUT_ROOT/matrix_meta.json"

python3 - <<PY
import json, os, platform, subprocess, time
from pathlib import Path
out = Path(os.environ["OUT_ROOT"]) if False else Path("$OUT_ROOT")
meta = {
  "phase": "$PHASE",
  "repeats": int("$REPEATS"),
  "config": "$CONFIG",
  "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "hostname": platform.node(),
  "kubeconfig": os.environ.get("KUBECONFIG"),
}
try:
  ver = subprocess.check_output(["kubectl","version","-o","json"], text=True)
  meta["kubectl_version_json"] = ver[:2000]
except Exception as exc:
  meta["kubectl_version_error"] = str(exc)
(out / "matrix_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
print(json.dumps(meta, indent=2))
PY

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
    >"$dir.console.log" 2>&1
  local rc=$?
  set -e
  echo "=== $(date -u +%H:%M:%S)Z END $platform $mode session=$session rc=$rc ==="
  echo "$rc" >"$dir.exit_code"
  return 0  # continue matrix; failures preserved on disk
}

COMBOS=(
  "native_pod reference"
  "native_pod idle"
  "substrate reference"
  "substrate idle"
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
  if p.suffix == ".log" or p.name.endswith(".exit_code") or p.name == "matrix_meta.json":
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
