#!/usr/bin/env bash
# Sequential Scenario A controlled matrix on one reservation.
#
# Usage:
#   ./benchmark/scripts/run_controlled_matrix.sh validation
#   APPROVE_REPEATS=1 ./benchmark/scripts/run_controlled_matrix.sh pilot 5
#   DRY_RUN=1 ./benchmark/scripts/run_controlled_matrix.sh validation
#
# Environment:
#   CONFIG          YAML config (default: scenario_a_ghcr_status_api.yaml)
#   OUT_ROOT        Campaign output directory
#   PRESERVE_DIR    Optional early rsync destination
#   PLATFORMS       Space-separated platforms (default: native_pod substrate agent_sandbox)
#   MODES           Space-separated modes (default: reference idle)
#   KUBECONFIG      Passed through to kubectl / adapters
#   STOP_ON_FAIL    1 for validation (default); 0 to continue after failures
#   APPROVE_REPEATS Must be 1 to run phase=pilot / repeats>1 after validation gate
#   DRY_RUN         1 = print planned cells without executing
#   REQUIRE_TRACE   1 = acceptance requires trace_sha256_verify (default 1)
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

PHASE=${1:-validation}
REPEATS=${2:-1}
if [[ "$PHASE" == "pilot" && $# -lt 2 ]]; then
  REPEATS=5
fi

CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api.yaml}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT=${OUT_ROOT:-results/scenario_a_ghcr_${PHASE}_${STAMP}}
PRESERVE_DIR=${PRESERVE_DIR:-}
PLATFORMS=${PLATFORMS:-"native_pod substrate agent_sandbox"}
MODES=${MODES:-"reference idle"}
STOP_ON_FAIL=${STOP_ON_FAIL:-}
DRY_RUN=${DRY_RUN:-0}
APPROVE_REPEATS=${APPROVE_REPEATS:-0}
REQUIRE_TRACE=${REQUIRE_TRACE:-1}
WORKLOAD_VARIANT=${WORKLOAD_VARIANT:-ghcr_status_api}

if [[ -z "$STOP_ON_FAIL" ]]; then
  if [[ "$PHASE" == "validation" ]]; then
    STOP_ON_FAIL=1
  else
    STOP_ON_FAIL=0
  fi
fi

if [[ "$PHASE" != "validation" && "$REPEATS" -gt 1 && "$APPROVE_REPEATS" != "1" ]]; then
  echo "REFUSING: repeated experiments require APPROVE_REPEATS=1 after a passed validation gate" >&2
  exit 2
fi
if [[ "$PHASE" == "pilot" && "$APPROVE_REPEATS" != "1" ]]; then
  echo "REFUSING: pilot phase requires APPROVE_REPEATS=1" >&2
  exit 2
fi

KNOWN_NOW="native_pod substrate agent_sandbox"
FUTURE="opensandbox_batch opensandbox_fast"
for p in $PLATFORMS; do
  case " $KNOWN_NOW $FUTURE " in
    *" $p "*) ;;
    *)
      echo "REFUSING: unknown platform '$p'" >&2
      exit 2
      ;;
  esac
  case " $FUTURE " in
    *" $p "*)
      echo "REFUSING: platform '$p' is reserved but not registered in benchmark.run yet" >&2
      exit 2
      ;;
  esac
done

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
  "platforms": "$PLATFORMS".split(),
  "modes": "$MODES".split(),
  "workload_variant": "$WORKLOAD_VARIANT",
  "dry_run": "$DRY_RUN" == "1",
  "stop_on_fail": "$STOP_ON_FAIL" == "1",
  "campaign_id": out.name,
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
  rsync -a "$dir" "$dir.console.log" "$dir.exit_code" "$dir.acceptance.json" \
    "$PRESERVE_DIR/" 2>/dev/null || \
    cp -a "$dir" "$dir.console.log" "$dir.exit_code" "$dir.acceptance.json" \
      "$PRESERVE_DIR/" 2>/dev/null || true
}

allocate_dir() {
  local base=$1
  if [[ ! -e "$base" ]]; then
    echo "$base"
    return
  fi
  local i=1
  while [[ -e "${base}__attempt${i}" ]]; do
    i=$((i + 1))
  done
  echo "${base}__attempt${i}"
}

run_one() {
  local platform=$1 mode=$2 session=$3
  local requested="$OUT_ROOT/${platform}_${mode}_s${session}"
  local dir
  dir=$(allocate_dir "$requested")
  echo "=== $(date -u +%H:%M:%S)Z START $platform $mode session=$session -> $dir ==="

  if [[ "$DRY_RUN" == "1" ]]; then
    echo "DRY_RUN: python3 -m benchmark.run --platform $platform --mode $mode --config $CONFIG --run-dir $dir"
    echo "0" >"$dir.exit_code"
    mkdir -p "$dir"
    printf '%s\n' '{"verdict":"BLOCKED","reasons":["dry_run"],"checks":{}}' >"$dir.acceptance.json"
    return 0
  fi

  set +e
  python3 -m benchmark.run \
    --platform "$platform" \
    --mode "$mode" \
    --workload-variant "$WORKLOAD_VARIANT" \
    --config "$CONFIG" \
    --run-dir "$dir" \
    ${KUBECONFIG:+--kubeconfig "$KUBECONFIG"} \
    >"$dir.console.log" 2>&1
  local rc=$?
  set -e
  echo "$rc" >"$dir.exit_code"

  # Prefer the actual directory created by benchmark.run (may add __attemptN).
  local actual="$dir"
  if [[ ! -d "$actual" ]]; then
    # run.py may have rewritten the path; parse from console if present.
    actual=$(python3 - <<PY
from pathlib import Path
import re
text = Path("$dir.console.log").read_text(errors="replace")
m = re.search(r'"run_dir":\s*"([^"]+)"', text)
print(m.group(1) if m else "$dir")
PY
)
  fi

  set +e
  python3 - <<PY
import json
from pathlib import Path
from benchmark.validation.acceptance import evaluate_run_dir
run_dir = Path("$actual")
result = evaluate_run_dir(
    run_dir,
    mode="$mode",
    exit_code=int(Path("$dir.exit_code").read_text().strip() or "1"),
    require_trace_verify=("$REQUIRE_TRACE" == "1"),
)
Path("$dir.acceptance.json").write_text(json.dumps(result.to_dict(), indent=2) + "\n")
if Path(str(run_dir) + ".acceptance.json") != Path("$dir.acceptance.json"):
    Path(str(run_dir) + ".acceptance.json").write_text(
        json.dumps(result.to_dict(), indent=2) + "\n"
    )
print(json.dumps(result.to_dict(), indent=2))
if result.verdict == "FAIL":
    raise SystemExit(11)
if result.verdict == "BLOCKED":
    raise SystemExit(12)
PY
  local accept_rc=$?
  set -e
  echo "=== $(date -u +%H:%M:%S)Z END $platform $mode session=$session run_rc=$rc accept_rc=$accept_rc ==="
  preserve_session "$actual"

  if [[ "$accept_rc" -ne 0 ]]; then
    if [[ "$STOP_ON_FAIL" == "1" ]]; then
      echo "STOPPING: acceptance verdict not PASS (rc=$accept_rc); investigate before continuing" >&2
    fi
    return "$accept_rc"
  fi
  return 0
}

COMBOS=()
for platform in $PLATFORMS; do
  for mode in $MODES; do
    COMBOS+=("$platform $mode")
  done
done

GATE_PASS=1
for ((s=1; s<=REPEATS; s++)); do
  for combo in "${COMBOS[@]}"; do
    set -- $combo
    platform=$1
    mode=$2
    # Within each platform, run reference before idle when both are selected.
    if ! run_one "$platform" "$mode" "$s"; then
      GATE_PASS=0
      if [[ "$STOP_ON_FAIL" == "1" ]]; then
        break 2
      fi
    fi
  done
done

python3 - <<PY
import json, time
from pathlib import Path
root = Path("$OUT_ROOT")
rows = []
for accept in sorted(root.glob("*.acceptance.json")):
  stem = accept.name[: -len(".acceptance.json")]
  run_dir = root / stem
  exit_f = Path(str(run_dir) + ".exit_code")
  row = {
    "run_dir": str(run_dir),
    "exit_code": int(exit_f.read_text()) if exit_f.exists() else None,
    "acceptance": json.loads(accept.read_text()),
  }
  summary = run_dir / "summary.json"
  if summary.exists():
    row["summary"] = json.loads(summary.read_text())
  rows.append(row)
verdicts = [r.get("acceptance", {}).get("verdict") for r in rows]
report = {
  "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "campaign": root.name,
  "phase": "$PHASE",
  "runs": rows,
  "verdict_counts": {
    "PASS": verdicts.count("PASS"),
    "FAIL": verdicts.count("FAIL"),
    "BLOCKED": verdicts.count("BLOCKED"),
  },
  "gate_pass": all(v == "PASS" for v in verdicts) and len(verdicts) > 0,
}
(root / "matrix_report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
PY

if [[ -n "$PRESERVE_DIR" ]]; then
  mkdir -p "$PRESERVE_DIR"
  cp -a "$OUT_ROOT/matrix_meta.json" "$OUT_ROOT/matrix_report.json" "$PRESERVE_DIR/" 2>/dev/null || true
fi

if [[ "$GATE_PASS" -ne 1 ]]; then
  exit 1
fi
