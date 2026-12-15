# --- Authorization audit on execution host (APPROVE_REPEATS remains 0) ---
say "phase=authorization_audit_on_cp"
"${SSH[@]}" "root@$CP" "bash -s" <<REMOTE 2>&1 | tee "$EVID/authorization_audit_cp.log"
set -euo pipefail
export PATH=/root/.venv-py314/bin:/root/.local/bin:\$PATH
export PYTHONPATH=/root/Agent_Sandbox_tools
cd /root/Agent_Sandbox_tools
/root/.venv-py314/bin/python - <<'PY'
import importlib.metadata as md, sys
from pathlib import Path
req=Path("/root/Agent_Sandbox/benchmark/requirements.txt").read_text().splitlines()
want={}
for line in req:
  line=line.strip()
  if not line or line.startswith("#") or "==" not in line: continue
  n,v=line.split("==",1); want[n.strip()]=v.strip()
bad=[]
for n,v in want.items():
  try: have=md.version(n)
  except md.PackageNotFoundError:
    bad.append(f"missing:{n}"); continue
  if have!=v: bad.append(f"{n}:have={have}:want={v}")
print("python", sys.version)
assert sys.version_info[:3]==(3,14,11), sys.version
assert not bad, bad
print("DEP_VERIFY_OK", len(want))
PY
AGG=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
VM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
BM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json
sha256sum "\$VM_GATE" "\$BM_GATE" | tee /root/preserve/original_gate_hashes_cp.txt
/root/.venv-py314/bin/python - <<'PY'
from pathlib import Path
from benchmark.validation.gate import verify_aggregate_campaign_gate
from benchmark.validation.stratum_equivalence import verify_stratum_code_equivalence, reverify_equivalence_document
import json, hashlib
agg_path=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json")
vm_gate=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json")
bm_gate=Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json")
agg=json.loads(agg_path.read_text())
cert=(agg.get("stratum_code_equivalence") or {}).get("certificate") or {}
paths={"vm_stratum_gate.json": vm_gate, "bare_metal_stratum_gate.json": bm_gate}
for k,p in paths.items():
  h=hashlib.sha256(p.read_bytes()).hexdigest()
  assert cert.get("original_gate_file_sha256",{}).get(k)==h, (k,h,cert.get("original_gate_file_sha256"))
live=verify_stratum_code_equivalence(repo=Path("/root/Agent_Sandbox_tools"), older_sha="55a10e0cddec365694a1b29a03ebe07370225184", newer_sha="44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8", require_approved_pair=True)
assert live.ok, live.reasons
rev=reverify_equivalence_document(cert, repo=Path("/root/Agent_Sandbox_tools"), original_gate_paths=paths)
assert rev.ok, rev.reasons
r=verify_aggregate_campaign_gate(
  agg_path,
  git_sha="44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8",
  image="ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52",
  config_digest="9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6",
  trace_sha256="67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a",
  idle_duration_s=243,
  repeat_stratum="vm",
  repeat_platforms=["native_pod","substrate","agent_sandbox","opensandbox_batch"],
  repo=Path("/root/Agent_Sandbox_tools"),
  original_gate_paths=paths,
)
print("aggregate_vm_auth", r.ok, r.reasons)
assert r.ok, r.reasons
print("AGGREGATE_AUTH_OK")
PY
set -a; source /root/Agent_Sandbox/benchmark/configs/runtime.env; set +a
mkdir -p /root/preserve/dry_run_vm_auth
APPROVE_REPEATS=1 DRY_RUN=1 REQUIRE_PRESERVE=0 \
  EXECUTION_REPO=/root/Agent_Sandbox \
  STRATUM_HOST_CLASS=vm \
  SCENARIO_A_WORKLOAD_NODE="$WORKER_NODE" \
  CONFIG=/root/Agent_Sandbox/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml \
  VALIDATION_GATE_REPORT=/root/Agent_Sandbox_tools/\$AGG \
  ORIGINAL_VM_GATE=/root/Agent_Sandbox_tools/\$VM_GATE \
  ORIGINAL_BM_GATE=/root/Agent_Sandbox_tools/\$BM_GATE \
  PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
  MODES="reference idle" \
  OUT_ROOT=/root/preserve/dry_run_vm_auth \
  bash /root/Agent_Sandbox_tools/benchmark/scripts/run_controlled_matrix.sh pilot 5 \
  | tee /root/preserve/matrix_auth_dry_run.log
set +e
APPROVE_REPEATS=0 DRY_RUN=1 REQUIRE_PRESERVE=0 \
  EXECUTION_REPO=/root/Agent_Sandbox \
  STRATUM_HOST_CLASS=vm \
  VALIDATION_GATE_REPORT=/root/Agent_Sandbox_tools/\$AGG \
  ORIGINAL_VM_GATE=/root/Agent_Sandbox_tools/\$VM_GATE \
  ORIGINAL_BM_GATE=/root/Agent_Sandbox_tools/\$BM_GATE \
  PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
  bash /root/Agent_Sandbox_tools/benchmark/scripts/run_controlled_matrix.sh pilot 5 \
  > /root/preserve/matrix_auth_dry_run_approve0.log 2>&1
ec=\$?
set -e
[[ "\$ec" -ne 0 ]] || exit 1
grep -q APPROVE_REPEATS /root/preserve/matrix_auth_dry_run_approve0.log
echo AUTH_AUDIT_OK
REMOTE
grep -q DEP_VERIFY_OK "$EVID/authorization_audit_cp.log" || fail "dependency verify failed on CP"
grep -q AGGREGATE_AUTH_OK "$EVID/authorization_audit_cp.log" || fail "aggregate auth failed on CP"
grep -q AUTH_AUDIT_OK "$EVID/authorization_audit_cp.log" || fail "authorization audit incomplete"
rsync -az -e "$RSYNC_SSH" \
  "root@$CP:/root/preserve/original_gate_hashes_cp.txt" \
  "root@$CP:/root/preserve/matrix_auth_dry_run.log" \
  "root@$CP:/root/preserve/matrix_auth_dry_run_approve0.log" \
  "root@$CP:/root/preserve/python_version.txt" \
  "$EVID/" || true
mkdir -p "$PRESERVE/auth_audit"
cp -a "$EVID"/matrix_auth_dry_run*.log "$EVID"/original_gate_hashes_cp.txt "$PRESERVE/auth_audit/" 2>/dev/null || true
say "phase=authorization_audit_ok"

{
  echo "status=PREP_COMPLETE_AWAITING_APPROVE_REPEATS"
  echo "approve_repeats=0"
  echo "oar_job=$JOB_ID"
  echo "execution_sha=$GIT_SHA"
  echo "tools_sha=$TOOLS_SHA"
  echo "cp=$CP"
  echo "worker=$WORKER_NODE"
  echo "preserve=$PRESERVE"
  echo "formal_matrix_launched=0"
  echo "at=$(date -Is)"
} | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
say "phase=prep_complete APPROVE_REPEATS=0 formal_matrix_not_launched"
exit 0
