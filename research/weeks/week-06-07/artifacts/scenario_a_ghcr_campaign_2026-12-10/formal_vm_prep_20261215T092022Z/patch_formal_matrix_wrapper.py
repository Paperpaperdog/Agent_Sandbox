#!/usr/bin/env python3
from pathlib import Path

EVID = Path(__file__).resolve().parent
src = Path("/home/bjin/tools-e22140b/benchmark/scripts/run_controlled_matrix.sh")
dst = EVID / "run_controlled_matrix_formal_vm.sh"
text = src.read_text()

old = """GATE_PASS=1
for ((s=1; s<=REPEATS; s++)); do
  for combo in \"${COMBOS[@]}\"; do
    set -- $combo
    platform=$1
    mode=$2
    if ! run_one \"$platform\" \"$mode\" \"$s\"; then
      GATE_PASS=0
      if [[ \"$STOP_ON_FAIL\" == \"1\" ]]; then
        break 2
      fi
    fi
  done
done""".replace('\\"', '"')

new = r"""GATE_PASS=1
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
done"""

if old not in text:
    raise SystemExit("matrix loop not found in source")

text = text.replace(
    "# Sequential Scenario A controlled matrix on one reservation.\n",
    "# Sequential Scenario A controlled matrix on one reservation.\n"
    "# FORMAL VM WRAPPER (prep evidence): stop on preserve/reclaim/infra;\n"
    "# ordinary workload FAIL may continue when STOP_ON_FAIL=0.\n"
    "# Use with PYTHONPATH from tools tip e22140b; do not treat as frozen runtime.\n",
    1,
)
text = text.replace(old, new, 1)
dst.write_text(text)
print("wrote", dst)
