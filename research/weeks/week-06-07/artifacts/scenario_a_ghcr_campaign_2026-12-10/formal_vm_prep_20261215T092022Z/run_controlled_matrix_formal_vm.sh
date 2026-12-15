#!/usr/bin/env bash
# Sequential Scenario A controlled matrix on one reservation.
# FORMAL VM WRAPPER (prep evidence): stop on preserve/reclaim/infra;
# ordinary workload FAIL may continue when STOP_ON_FAIL=0.
# Use with PYTHONPATH from tools tip e22140b; do not treat as frozen runtime.
#
# Usage:
#   ./benchmark/scripts/run_controlled_matrix.sh validation
#   APPROVE_REPEATS=1 VALIDATION_GATE_REPORT=.../validation_gate.json \
#     ./benchmark/scripts/run_controlled_matrix.sh pilot 5
#   DRY_RUN=1 ./benchmark/scripts/run_controlled_matrix.sh validation
#
# Environment:
#   CONFIG                   YAML config (default: scenario_a_ghcr_status_api.yaml)
#   OUT_ROOT                 Campaign output directory
#   PRESERVE_DIR             Durable off-reservation copy destination (required unless DRY_RUN)
#   REQUIRE_PRESERVE         1 = refuse to run without PRESERVE_DIR (default 1 when not DRY_RUN)
#   PLATFORMS                Space-separated platforms
#   MODES                    Space-separated modes
#   KUBECONFIG               Passed through to kubectl / adapters
#   ENV_FILE                 Local runtime.env with secrets/live IDs (not committed).
#                            Must not contain GIT_SHA / APPROVE_REPEATS / other
#                            orchestration controls; process env always wins.
#   GIT_SHA                  Override git HEAD when the working tree has no .git (required non-empty)
#   STOP_ON_FAIL             1 for validation (default); 0 to continue after failures
#   APPROVE_REPEATS          Must be 1 for pilot / repeats>1 AND a matching PASS gate
#   VALIDATION_GATE_REPORT   Path to aggregate_campaign_gate.json (preferred) or
#                            a full five-platform validation_gate.json.
#                            Recognizes both exact-SHA
#                            (scenario_a_aggregate_campaign_gate_v1) and
#                            equivalence
#                            (scenario_a_aggregate_campaign_gate_v1_equivalence).
#   ORIGINAL_VM_GATE         Path to preserved vm_stratum_gate.json (required for
#                            equivalence-aware repeat authorization)
#   ORIGINAL_BM_GATE         Path to preserved bare_metal_stratum_gate.json
#   DRY_RUN                  1 = print planned cells without executing
#   REQUIRE_TRACE            1 = acceptance requires trace_sha256_verify (default 1)
#   STRATUM_HOST_CLASS       vm | bare_metal (required for repeats; selects
#                            experimentally validated execution SHA)
#   EXECUTION_REPO           Checkout that supplies workload/runtime code and the
#                            execution Git SHA (default: tools ROOT). Set this to
#                            the experimentally validated tip while invoking the
#                            matrix script / PYTHONPATH from the authorization-
#                            tool revision.
#   SCENARIO_A_WORKLOAD_NODE Intended worker hostname for all four VM platforms
set -euo pipefail

# Authorization-tool root: prefer explicit TOOLS_ROOT / PYTHONPATH, then the
# normal repo-relative layout, then the CP staging path used by prep.
SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
if [[ -n "${TOOLS_ROOT:-}" ]]; then
  ROOT=$(cd -- "$TOOLS_ROOT" && pwd)
elif [[ -d "$SCRIPT_DIR/../../benchmark/scripts" ]]; then
  ROOT=$(cd -- "$SCRIPT_DIR/../.." && pwd)
elif [[ -d /root/Agent_Sandbox_tools/benchmark/scripts ]]; then
  ROOT=/root/Agent_Sandbox_tools
else
  echo "REFUSING: cannot resolve authorization-tool ROOT from $0; set TOOLS_ROOT" >&2
  exit 2
fi
EXECUTION_REPO=${EXECUTION_REPO:-${EXECUTION_REPO_DEFAULT:-/root/Agent_Sandbox}}
if [[ ! -d "$EXECUTION_REPO" && -d /root/Agent_Sandbox ]]; then
  EXECUTION_REPO=/root/Agent_Sandbox
fi
# Prefer authorization-tool modules from ROOT; keep any caller PYTHONPATH after.
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
cd "$EXECUTION_REPO"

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
VALIDATION_GATE_REPORT=${VALIDATION_GATE_REPORT:-}
REQUIRE_TRACE=${REQUIRE_TRACE:-1}
WORKLOAD_VARIANT=${WORKLOAD_VARIANT:-ghcr_status_api}
GIT_SHA=${GIT_SHA:-}
REQUIRE_PRESERVE=${REQUIRE_PRESERVE:-}
ENV_FILE=${ENV_FILE:-}

# Load runtime.env via Python so orchestration controls cannot be clobbered
# (``set -a; source`` previously overwrote GIT_SHA / APPROVE_REPEATS, including
# empty OPEN_SANDBOX_API_KEY= after a scrub).
if [[ -n "$ENV_FILE" ]]; then
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "REFUSING: ENV_FILE does not exist: $ENV_FILE" >&2
    exit 2
  fi
  _env_exports="$(
    ENV_FILE_PATH="$ENV_FILE" \
    GIT_SHA="$GIT_SHA" APPROVE_REPEATS="$APPROVE_REPEATS" \
    PRESERVE_DIR="$PRESERVE_DIR" KUBECONFIG="${KUBECONFIG:-}" \
    OPEN_SANDBOX_API_KEY="${OPEN_SANDBOX_API_KEY:-}" \
    OPEN_SANDBOX_DOMAIN="${OPEN_SANDBOX_DOMAIN:-}" \
    OPENSANDBOX_FAST_TEMPLATE_ID="${OPENSANDBOX_FAST_TEMPLATE_ID:-}" \
    SCENARIO_A_WORKLOAD_NODE="${SCENARIO_A_WORKLOAD_NODE:-}" \
    ROOT_FOR_TOOLS="$ROOT" python3 - <<'PY'
import os, sys
from pathlib import Path
sys.path.insert(0, os.environ.get("ROOT_FOR_TOOLS") or "")
from benchmark.runtime_env import shell_exports_for_missing
try:
    print(shell_exports_for_missing(Path(os.environ["ENV_FILE_PATH"]), environ=os.environ))
except Exception as exc:
    print(f"REFUSING: ENV_FILE: {exc}", file=sys.stderr)
    raise SystemExit(2)
PY
  )" || exit 2
  # shellcheck disable=SC2086
  eval "$_env_exports"
  unset _env_exports
fi

# Fail closed before any cell when OpenSandbox platforms need credentials.
python3 - <<PY
import os, sys
sys.path.insert(0, "$ROOT")
from benchmark.runtime_env import require_opensandbox_credentials
platforms = """$PLATFORMS""".split()
try:
    require_opensandbox_credentials(platforms)
except ValueError as exc:
    print(f"REFUSING: {exc}", file=sys.stderr)
    raise SystemExit(2)
PY

if [[ -z "$STOP_ON_FAIL" ]]; then
  if [[ "$PHASE" == "validation" ]]; then
    STOP_ON_FAIL=1
  else
    STOP_ON_FAIL=0
  fi
fi

if [[ -z "$REQUIRE_PRESERVE" ]]; then
  if [[ "$DRY_RUN" == "1" ]]; then
    REQUIRE_PRESERVE=0
  else
    REQUIRE_PRESERVE=1
  fi
fi

# Prevent bypass: validation mode is always a single session per cell.
if [[ "$PHASE" == "validation" && "$REPEATS" -gt 1 ]]; then
  echo "REFUSING: validation phase forbids REPEATS>1 (got $REPEATS); use pilot after a PASS gate" >&2
  exit 2
fi

if [[ "$REQUIRE_PRESERVE" == "1" && -z "$PRESERVE_DIR" ]]; then
  echo "REFUSING: PRESERVE_DIR is required so cell artifacts survive reservation expiry" >&2
  exit 2
fi

needs_gate=0
if [[ "$PHASE" == "pilot" || "$REPEATS" -gt 1 ]]; then
  needs_gate=1
fi

if [[ "$needs_gate" -eq 1 ]]; then
  if [[ "$APPROVE_REPEATS" != "1" ]]; then
    echo "REFUSING: repeated experiments require APPROVE_REPEATS=1 and a PASS validation gate" >&2
    exit 2
  fi
  if [[ -z "$VALIDATION_GATE_REPORT" ]]; then
    echo "REFUSING: set VALIDATION_GATE_REPORT to aggregate_campaign_gate.json (preferred) or a full five-platform PASS validation_gate.json" >&2
    exit 2
  fi
  python3 - <<PY
import json, os, platform, sys, yaml
from pathlib import Path
# Authorization-tool modules must win over the execution checkout's older tree
# (cwd is on sys.path[0] after cd "\$EXECUTION_REPO").
sys.path.insert(0, "$ROOT")
from benchmark.adapters.workload_launch import GHCR_STATUS_API_IMAGE
from benchmark.validation.gate import (
    AGGREGATE_GATE_SCHEMA,
    AGGREGATE_GATE_SCHEMA_EQUIVALENCE,
    FULL_CAMPAIGN_MODES,
    FULL_CAMPAIGN_PLATFORMS,
    config_sha256,
    expected_execution_sha_for_stratum,
    missing_campaign_provenance,
    resolve_execution_git_sha,
    verify_aggregate_campaign_gate,
    verify_validation_gate,
)

config_path = Path("$CONFIG")
cfg = yaml.safe_load(config_path.read_text()) or {}
image = str((cfg.get("workload") or {}).get("image") or GHCR_STATUS_API_IMAGE)
repo = Path("$EXECUTION_REPO")
git_sha, spoof_reasons = resolve_execution_git_sha(
  repo=repo,
  git_sha_override=(os.environ.get("GIT_SHA") or "").strip() or None,
)
if spoof_reasons:
  print(
    "REFUSING: execution Git SHA resolution failed:",
    "; ".join(spoof_reasons),
    file=sys.stderr,
  )
  print(
    "Do not spoof GIT_SHA over a resolvable HEAD to bypass stratum pins.",
    file=sys.stderr,
  )
  raise SystemExit(2)
wl = cfg.get("workload") or {}
trace = str(wl.get("trace_sha256") or "")
idle = (
  (cfg.get("idle") or {}).get("duration_s")
  or (cfg.get("experiment") or {}).get("idle_duration_s")
  or wl.get("idle_gap_seconds")
  or 243
)
env = {
  "hostname": platform.node(),
  "kubeconfig": os.environ.get("KUBECONFIG") or "",
  "python_executable": sys.executable,
  "python_version": platform.python_version(),
}
missing = missing_campaign_provenance(
  git_sha=git_sha,
  image=image,
  config_digest=config_sha256(config_path),
  environment=env,
)
if missing:
  print("REFUSING: incomplete campaign provenance:", "; ".join(missing), file=sys.stderr)
  raise SystemExit(2)
gate_path = Path("$VALIDATION_GATE_REPORT")
doc = json.loads(gate_path.read_text())
schema = str(doc.get("schema") or "")
stratum = (os.environ.get("STRATUM_HOST_CLASS") or "").strip().lower().replace("-", "_")
if schema in (AGGREGATE_GATE_SCHEMA, AGGREGATE_GATE_SCHEMA_EQUIVALENCE):
  if not stratum:
    print(
      "REFUSING: STRATUM_HOST_CLASS=vm|bare_metal is required for aggregate "
      "repeat authorization",
      file=sys.stderr,
    )
    raise SystemExit(2)
  original_gate_paths = None
  if schema == AGGREGATE_GATE_SCHEMA_EQUIVALENCE:
    # Bind certificate to preserved original stratum gates (byte hashes).
    vm_gate = (os.environ.get("ORIGINAL_VM_GATE") or "").strip()
    bm_gate = (os.environ.get("ORIGINAL_BM_GATE") or "").strip()
    if not vm_gate or not bm_gate:
      print(
        "REFUSING: equivalence-aware repeats require ORIGINAL_VM_GATE and "
        "ORIGINAL_BM_GATE paths to the preserved original stratum gates",
        file=sys.stderr,
      )
      raise SystemExit(2)
    original_gate_paths = {
      "vm_stratum_gate.json": vm_gate,
      "bare_metal_stratum_gate.json": bm_gate,
    }
    want = expected_execution_sha_for_stratum(doc, stratum=stratum)
    tool = str(doc.get("verification_tool_git_sha") or "")
    print(
      json.dumps(
        {
          "repeat_stratum": stratum,
          "execution_git_sha": git_sha,
          "expected_execution_sha": want,
          "verification_tool_git_sha": tool,
          "note": (
            "execution_git_sha must match the experimentally validated "
            "stratum tip; verification_tool_git_sha is not an execution source"
          ),
        },
        indent=2,
      )
    )
  result = verify_aggregate_campaign_gate(
    gate_path,
    git_sha=git_sha,
    image=image,
    config_digest=config_sha256(config_path),
    trace_sha256=trace,
    idle_duration_s=idle,
    repeat_platforms="$PLATFORMS".split(),
    repeat_stratum=stratum,
    repo=repo,
    original_gate_paths=original_gate_paths,
  )
else:
  # Legacy full five-platform gate still accepted; partial gates must not authorize.
  # Equivalence aggregates must never fall through here.
  if "equivalence" in schema:
    print(
      "REFUSING: unrecognized equivalence aggregate schema "
      f"{schema!r}; expected {AGGREGATE_GATE_SCHEMA_EQUIVALENCE!r}",
      file=sys.stderr,
    )
    raise SystemExit(2)
  result = verify_validation_gate(
    gate_path,
    git_sha=git_sha,
    image=image,
    config_path=str(config_path),
    config_digest=config_sha256(config_path),
    platforms=FULL_CAMPAIGN_PLATFORMS,
    modes=FULL_CAMPAIGN_MODES,
    environment=env,
    require_full_campaign=True,
  )
print(result.to_dict())
if not result.ok:
  print("REFUSING: campaign validation gate check failed:", "; ".join(result.reasons), file=sys.stderr)
  raise SystemExit(2)
PY
fi

KNOWN_NOW="native_pod substrate agent_sandbox opensandbox_batch opensandbox_fast"
for p in $PLATFORMS; do
  case " $KNOWN_NOW " in
    *" $p "*) ;;
    *)
      echo "REFUSING: unknown platform '$p'" >&2
      exit 2
      ;;
  esac
done

mkdir -p "$OUT_ROOT"

python3 - <<PY
import json, os, platform, subprocess, sys, time, yaml
from pathlib import Path
sys.path.insert(0, "$ROOT")
from benchmark.adapters.workload_launch import GHCR_STATUS_API_IMAGE
from benchmark.validation.gate import (
    config_sha256,
    missing_campaign_provenance,
    resolve_execution_git_sha,
)
out = Path("$OUT_ROOT")
config_path = Path("$CONFIG")
cfg = yaml.safe_load(config_path.read_text()) or {} if config_path.exists() else {}
image = str((cfg.get("workload") or {}).get("image") or GHCR_STATUS_API_IMAGE)
git_sha, spoof_reasons = resolve_execution_git_sha(
  repo=Path("$EXECUTION_REPO"),
  git_sha_override=(os.environ.get("GIT_SHA") or "").strip() or None,
)
if spoof_reasons:
  print(
    "REFUSING: execution Git SHA resolution failed:",
    "; ".join(spoof_reasons),
    file=sys.stderr,
  )
  raise SystemExit(2)
config_digest = config_sha256(config_path) if config_path.exists() else ""
meta = {
  "phase": "$PHASE",
  "repeats": int("$REPEATS"),
  "config": "$CONFIG",
  "config_sha256": config_digest or None,
  "git_sha": git_sha,
  "execution_git_sha": git_sha,
  "execution_repo": "$EXECUTION_REPO",
  "authorization_tools_root": "$ROOT",
  "stratum_host_class": (os.environ.get("STRATUM_HOST_CLASS") or "").strip() or None,
  "image": image,
  "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
  "hostname": platform.node(),
  "kubeconfig": os.environ.get("KUBECONFIG") or "",
  "preserve_dir": "$PRESERVE_DIR" or None,
  "require_preserve": "$REQUIRE_PRESERVE" == "1",
  "platforms": "$PLATFORMS".split(),
  "modes": "$MODES".split(),
  "workload_variant": "$WORKLOAD_VARIANT",
  "dry_run": "$DRY_RUN" == "1",
  "stop_on_fail": "$STOP_ON_FAIL" == "1",
  "campaign_id": out.name,
  "validation_gate_report": "$VALIDATION_GATE_REPORT" or None,
  "approve_repeats": "$APPROVE_REPEATS" == "1",
  "python_executable": sys.executable,
  "python_version": platform.python_version(),
}
if "$DRY_RUN" != "1":
  missing = missing_campaign_provenance(
    git_sha=git_sha,
    image=image,
    config_digest=config_digest,
    environment={
      "hostname": meta["hostname"],
      "kubeconfig": meta["kubeconfig"],
    },
  )
  if missing:
    print(
      "REFUSING: campaign metadata provenance incomplete:",
      "; ".join(missing),
      file=sys.stderr,
    )
    print(
      "Hint: checkout the stratum experimentally validated tip "
      "(or export GIT_SHA only when .git is absent); "
      "set KUBECONFIG; use a digest-pinned image in CONFIG.",
      file=sys.stderr,
    )
    raise SystemExit(2)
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
  local base dest
  if [[ -z "$PRESERVE_DIR" ]]; then
    if [[ "$REQUIRE_PRESERVE" == "1" ]]; then
      echo "PRESERVE_FAILED: PRESERVE_DIR unset" >&2
      return 13
    fi
    return 0
  fi
  mkdir -p "$PRESERVE_DIR"
  base=$(basename "$dir")
  if command -v rsync >/dev/null 2>&1; then
    if ! rsync -a "$dir" "$dir.console.log" "$dir.exit_code" "$dir.acceptance.json" \
      "$PRESERVE_DIR/"; then
      echo "PRESERVE_FAILED: rsync error for $dir" >&2
      return 13
    fi
  else
    if ! cp -a "$dir" "$dir.console.log" "$dir.exit_code" "$dir.acceptance.json" \
      "$PRESERVE_DIR/"; then
      echo "PRESERVE_FAILED: cp error for $dir" >&2
      return 13
    fi
  fi
  # Verify durable copies exist (directory or file cells).
  dest="$PRESERVE_DIR/$base"
  if [[ ! -e "$dest" ]]; then
    echo "PRESERVE_FAILED: missing dest $dest" >&2
    return 13
  fi
  for suffix in console.log exit_code acceptance.json; do
    if [[ ! -f "$PRESERVE_DIR/${base}.${suffix}" && ! -f "$dir.${suffix}" ]]; then
      # Source itself may be absent for some early failures; require dest when source exists.
      :
    fi
    if [[ -e "$dir.${suffix}" && ! -e "$PRESERVE_DIR/${base}.${suffix}" ]]; then
      echo "PRESERVE_FAILED: missing $PRESERVE_DIR/${base}.${suffix}" >&2
      return 13
    fi
  done
  echo "PRESERVED $base -> $PRESERVE_DIR"
  return 0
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
    ${ENV_FILE:+--env-file "$ENV_FILE"} \
    ${KUBECONFIG:+--kubeconfig "$KUBECONFIG"} \
    >"$dir.console.log" 2>&1
  local rc=$?
  set -e
  echo "$rc" >"$dir.exit_code"

  local actual="$dir"
  if [[ ! -d "$actual" ]]; then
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
  if ! preserve_session "$actual"; then
    echo "STOPPING: artifact preservation failed for $actual" >&2
    return 13
  fi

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
# Formal policy:
# - REPEATS is the count of *scheduled attempts* per (platform, mode).
# - A successful repetition is only a PASS cell; failures keep distinct
#   __attemptN directories via allocate_dir and are never silently replaced.
# - Preserve/infra/reclaim failures abort immediately even when STOP_ON_FAIL=0.
# - Ordinary workload FAIL may be recorded and continued when STOP_ON_FAIL=0.
for ((s=1; s<=REPEATS; s++)); do
  for combo in "${COMBOS[@]}"; do
    set -- $combo
    platform=$1
    mode=$2
    set +e
    run_one "$platform" "$mode" "$s"
    cell_rc=$?
    set -e
    if [[ "$cell_rc" -ne 0 ]]; then
      GATE_PASS=0
      if [[ "$cell_rc" -eq 13 ]]; then
        echo "STOPPING: preservation/infrastructure failure (rc=13) — formal execution aborted" >&2
        break 2
      fi
      latest_accept=$(ls -1t "$OUT_ROOT"/${platform}_${mode}_s${s}*.acceptance.json 2>/dev/null | head -1 || true)
      if [[ -n "${latest_accept:-}" ]]; then
        stop_infra=$(ACCEPT_PATH="$latest_accept" python3 - <<'PY'
import json, os
from pathlib import Path
d = json.loads(Path(os.environ["ACCEPT_PATH"]).read_text())
reasons = [str(r) for r in (d.get("reasons") or [])]
checks = d.get("checks") or {}
fatal_keys = (
    "physical_reclamation_failed",
    "physical_reclaim_evidence_unavailable",
    "logical_deleted_not_true",
    "release_event_missing",
    "missing_events_jsonl",
)
fatal = any(
    r == k or r.startswith(k + ":") or k in r
    for r in reasons
    for k in fatal_keys
)
if checks.get("physically_reclaimed") is False:
    fatal = True
print("1" if fatal else "0")
PY
)
        if [[ "$stop_infra" == "1" ]]; then
          echo "STOPPING: reclaim/infrastructure acceptance failure in $latest_accept" >&2
          echo "PRESERVED_FAILURE_PATH=$latest_accept" >&2
          break 2
        fi
      fi
      echo "RECORDED_FAILURE platform=$platform mode=$mode scheduled_session=$s rc=$cell_rc (not a successful repetition)" >&2
      if [[ "$STOP_ON_FAIL" == "1" ]]; then
        break 2
      fi
    fi
  done
done

python3 - <<PY
import json, os, sys, time, yaml
from pathlib import Path
sys.path.insert(0, "$ROOT")
from benchmark.adapters.workload_launch import GHCR_STATUS_API_IMAGE
from benchmark.validation.gate import (
    BARE_METAL_STRATUM_PLATFORMS,
    VM_STRATUM_PLATFORMS,
    build_aggregate_campaign_gate_document,
    build_stratum_gate_document,
    build_validation_gate_document,
    config_sha256,
    git_head_sha,
)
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

# Persist a machine-checkable gate document for later APPROVE_REPEATS use.
meta = json.loads((root / "matrix_meta.json").read_text())
config_path = Path("$CONFIG")
cfg = yaml.safe_load(config_path.read_text()) or {} if config_path.exists() else {}
workload = cfg.get("workload") or {}
image = str(workload.get("image") or GHCR_STATUS_API_IMAGE)
trace = str(workload.get("trace_sha256") or "")
idle = (
  (cfg.get("idle") or {}).get("duration_s")
  or (cfg.get("experiment") or {}).get("idle_duration_s")
  or workload.get("idle_gap_seconds")
  or 243
)
git_sha = str(meta.get("git_sha") or "").strip() or git_head_sha(Path("$EXECUTION_REPO"))
config_digest = str(meta.get("config_sha256") or "").strip() or config_sha256(config_path)
platforms = "$PLATFORMS".split()
modes = "$MODES".split()
stratum_host = (os.environ.get("STRATUM_HOST_CLASS") or "").strip()
if not stratum_host:
  if set(platforms) <= set(VM_STRATUM_PLATFORMS):
    stratum_host = "vm"
  elif set(platforms) <= set(BARE_METAL_STRATUM_PLATFORMS):
    stratum_host = "bare_metal"
environment = {
  "hostname": meta.get("hostname"),
  "kubeconfig": meta.get("kubeconfig") or "",
  "stratum_host_class": stratum_host,
}
gate_doc = build_validation_gate_document(
  matrix_report=report,
  matrix_meta=meta,
  git_sha=git_sha,
  image=image,
  config_path=str(config_path),
  config_digest=config_digest,
  platforms=platforms,
  modes=modes,
  environment=environment,
)
gate_doc["image"] = image
gate_doc["trace_sha256"] = trace
gate_doc["idle_duration_s"] = idle
(root / "validation_gate.json").write_text(json.dumps(gate_doc, indent=2) + "\n")
print("Wrote", root / "validation_gate.json", "gate_pass=", gate_doc.get("gate_pass"))

# Stratum-scoped gate when the platform set matches a stratum exactly.
if set(platforms) == set(VM_STRATUM_PLATFORMS):
  stratum_doc = build_stratum_gate_document(
    stratum="vm",
    matrix_report=report,
    matrix_meta=meta,
    git_sha=git_sha,
    image=image,
    config_path=str(config_path),
    config_digest=config_digest,
    modes=modes,
    environment=environment,
    trace_sha256=trace,
    idle_duration_s=idle,
  )
  (root / "vm_stratum_gate.json").write_text(json.dumps(stratum_doc, indent=2) + "\n")
  print("Wrote", root / "vm_stratum_gate.json", "gate_pass=", stratum_doc.get("gate_pass"))
elif set(platforms) == set(BARE_METAL_STRATUM_PLATFORMS):
  stratum_doc = build_stratum_gate_document(
    stratum="bare_metal",
    matrix_report=report,
    matrix_meta=meta,
    git_sha=git_sha,
    image=image,
    config_path=str(config_path),
    config_digest=config_digest,
    modes=modes,
    environment=environment,
    trace_sha256=trace,
    idle_duration_s=idle,
  )
  (root / "bare_metal_stratum_gate.json").write_text(
    json.dumps(stratum_doc, indent=2) + "\n"
  )
  print(
    "Wrote",
    root / "bare_metal_stratum_gate.json",
    "gate_pass=",
    stratum_doc.get("gate_pass"),
  )
PY

if [[ -n "$PRESERVE_DIR" ]]; then
  mkdir -p "$PRESERVE_DIR"
  preserve_files=(matrix_meta.json matrix_report.json validation_gate.json)
  for extra in vm_stratum_gate.json bare_metal_stratum_gate.json aggregate_campaign_gate.json; do
    if [[ -f "$OUT_ROOT/$extra" ]]; then
      preserve_files+=("$extra")
    fi
  done
  for f in "${preserve_files[@]}"; do
    if ! cp -a "$OUT_ROOT/$f" "$PRESERVE_DIR/"; then
      echo "PRESERVE_FAILED: could not copy $f to $PRESERVE_DIR" >&2
      exit 13
    fi
  done
  for f in matrix_meta.json matrix_report.json validation_gate.json; do
    if [[ ! -f "$PRESERVE_DIR/$f" ]]; then
      echo "PRESERVE_FAILED: missing $PRESERVE_DIR/$f after copy" >&2
      exit 13
    fi
  done
fi

if [[ "$GATE_PASS" -ne 1 ]]; then
  exit 1
fi
