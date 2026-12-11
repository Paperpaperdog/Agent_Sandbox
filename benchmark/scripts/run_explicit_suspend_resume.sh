#!/usr/bin/env bash
# Explicit SuspendActor/ResumeActor mechanism experiment (Substrate-only).
# Separate from native-idle Scenario A cells; does NOT modify the frozen campaign YAML.
#
# Usage (on CP or via SSH, with authorized cluster):
#   export PRESERVE_DIR=... GIT_SHA=$(git rev-parse HEAD) KUBECONFIG=...
#   ./benchmark/scripts/run_explicit_suspend_resume.sh
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api.yaml}
PRESERVE_DIR=${PRESERVE_DIR:?PRESERVE_DIR required}
GIT_SHA=${GIT_SHA:-$(git -C "$ROOT" rev-parse HEAD)}
KUBECONFIG=${KUBECONFIG:-/etc/kubernetes/admin.conf}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_ROOT=${OUT_ROOT:-results/scenario_a_explicit_suspend_resume_${STAMP}}
REQUIRE_TRACE=${REQUIRE_TRACE:-1}
export PYTHONPATH=${PYTHONPATH:-$ROOT}
export KUBECONFIG PATH=${PATH}

mkdir -p "$PRESERVE_DIR" "$ROOT/$OUT_ROOT"
cd "$ROOT"

{
  echo "experiment=explicit_suspend_resume"
  echo "git_sha=$GIT_SHA"
  echo "config=$CONFIG"
  echo "out_root=$OUT_ROOT"
  echo "started=$(date -Is)"
  echo "note=mechanism_experiment_not_native_idle"
} | tee "$PRESERVE_DIR/meta.env"

set +e
python3 -m benchmark.run \
  --platform substrate \
  --mode explicit_suspend_resume \
  --config "$CONFIG" \
  --workload-variant ghcr_status_api \
  --run-dir "$OUT_ROOT/substrate_explicit_suspend_resume_s1" \
  --kubeconfig "$KUBECONFIG" \
  --require-replay-exit-status \
  2>&1 | tee "$OUT_ROOT/console.log"
RUN_RC=${PIPESTATUS[0]}
set -e
echo "run_rc=$RUN_RC" | tee -a "$PRESERVE_DIR/meta.env"
echo "$RUN_RC" > "$OUT_ROOT/substrate_explicit_suspend_resume_s1.exit_code"

RUN_DIR="$OUT_ROOT/substrate_explicit_suspend_resume_s1"
# Capture exit from benchmark.run via console pipeline: re-evaluate from artifacts.
set +e
python3 - <<PY
import json
from pathlib import Path
from benchmark.validation.acceptance import evaluate_run_dir
run_dir = Path("$RUN_DIR")
exit_f = Path(str(run_dir) + ".exit_code")
# benchmark.run does not always write .exit_code; infer 0 if run_success present.
exit_code = 0
if exit_f.exists():
    exit_code = int(exit_f.read_text().strip() or "1")
else:
    events = (run_dir / "events.jsonl").read_text().splitlines() if (run_dir / "events.jsonl").exists() else []
    exit_code = 0 if any('"name": "run_success"' in e or '"name":"run_success"' in e for e in events) else 1
result = evaluate_run_dir(run_dir, mode="explicit_suspend_resume", exit_code=exit_code, require_trace_verify=True)
Path("$OUT_ROOT/substrate_explicit_suspend_resume_s1.acceptance.json").write_text(
    json.dumps(result.to_dict(), indent=2) + "\n"
)
print(json.dumps(result.to_dict(), indent=2))
raise SystemExit(0 if result.verdict == "PASS" else 11)
PY
ACC_RC=$?
set -e
echo "acceptance_rc=$ACC_RC" | tee -a "$PRESERVE_DIR/meta.env"

# Durable preserve (hard-fail if copy fails)
mkdir -p "$PRESERVE_DIR/explicit_suspend_resume_${STAMP}"
cp -a "$OUT_ROOT/." "$PRESERVE_DIR/explicit_suspend_resume_${STAMP}/"
test -f "$PRESERVE_DIR/explicit_suspend_resume_${STAMP}/substrate_explicit_suspend_resume_s1.acceptance.json"
echo "preserved=$PRESERVE_DIR/explicit_suspend_resume_${STAMP}" | tee -a "$PRESERVE_DIR/meta.env"
echo "finished=$(date -Is)" | tee -a "$PRESERVE_DIR/meta.env"
echo "EXPLICIT_SUSPEND_RESUME_DONE"
exit "$ACC_RC"
