#!/usr/bin/env python3
"""Harden formal VM prep orchestrator (prep-only; no frozen runtime changes)."""
from __future__ import annotations

from pathlib import Path

EVID = Path(__file__).resolve().parent
PATH = EVID / "orchestrate_formal_vm_prep.sh"


BATCH_SMOKE = r'''# 4) OpenSandbox Batch smoke — validated SDK + ownerRef Pod discovery (fail closed)
export OPEN_SANDBOX_API_KEY=$(cat /root/opensandbox-api-key.txt)
export OPEN_SANDBOX_DOMAIN=localhost:8080
export BATCH_SMOKE_IMAGE="$IMAGE"
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
  pkill -f 'port-forward.*opensandbox-server' 2>/dev/null || true
  nohup kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 \
    >/root/preserve/opensandbox-port-forward.log 2>&1 &
  sleep 3
fi
curl -fsS http://127.0.0.1:8080/health >/dev/null
python3 - <<'PY'
import json, os, subprocess, time
from datetime import timedelta
from pathlib import Path

try:
    from opensandbox.sync.sandbox import SandboxSync
    from opensandbox.config.connection_sync import ConnectionConfigSync
except ImportError:
    from opensandbox import SandboxSync, ConnectionConfigSync  # type: ignore

image = os.environ["BATCH_SMOKE_IMAGE"]
worker = os.environ["SCENARIO_A_WORKLOAD_NODE"]
ns = "opensandbox"
cfg = ConnectionConfigSync(
    domain=os.environ["OPEN_SANDBOX_DOMAIN"],
    api_key=os.environ["OPEN_SANDBOX_API_KEY"],
    protocol="http",
    request_timeout=timedelta(seconds=60),
    use_server_proxy=False,
)
# Validated Scenario A Batch acquire shape (requests=limits).
resource = {"cpu": "2", "memory": "4Gi"}
sb = SandboxSync.create(
    image,
    timeout=None,
    ready_timeout=timedelta(seconds=180),
    env={"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
    metadata={"scenario": "scenario-a", "platform": "opensandbox_batch", "phase": "prep_smoke"},
    resource=resource,
    resource_requests=resource,
    entrypoint=["sleep", "120"],
    connection_config=cfg,
)
sid = str(getattr(sb, "id", None) or getattr(sb, "sandbox_id", None) or "")
assert sid, "sandbox id missing from SandboxSync.create"
print("batch_sandbox_id", sid)

uid = None
pod_ns = pod_name = None
deadline = time.time() + 120
while time.time() < deadline and not (pod_ns and pod_name):
    if not uid:
        for kind in ("batchsandboxes.batch.opensandbox.io", "batchsandboxes", "sandboxes"):
            p = subprocess.run(
                ["kubectl", "-n", ns, "get", kind, sid, "-o", "json"],
                capture_output=True,
                text=True,
            )
            if p.returncode == 0:
                obj = json.loads(p.stdout)
                uid = str((obj.get("metadata") or {}).get("uid") or "")
                if uid:
                    print("batchsandbox_uid", uid, "kind", kind)
                    break
    pods = json.loads(
        subprocess.check_output(["kubectl", "get", "pods", "-A", "-o", "json"], text=True)
    )
    for item in pods.get("items") or []:
        refs = (item.get("metadata") or {}).get("ownerReferences") or []
        if uid and any(str(ref.get("uid") or "") == uid for ref in refs):
            pod_ns = item["metadata"]["namespace"]
            pod_name = item["metadata"]["name"]
            break
    if not (pod_ns and pod_name):
        time.sleep(3)
assert uid, f"BatchSandbox CR UID not found for sandbox_id={sid}"
assert pod_ns and pod_name, f"sandbox-owned Pod not discovered for uid={uid} sid={sid}"
print("batch_pod", f"{pod_ns}/{pod_name}")
Path("/root/preserve/smokes/batch_pod.txt").write_text(f"{pod_ns}/{pod_name}\n")

inspect = subprocess.check_output(
    [
        "python3",
        "/root/Agent_Sandbox/benchmark/scripts/workload_smoke_inspect.py",
        "--kubectl",
        "--namespace",
        pod_ns,
        "--pod",
        pod_name,
        "--expected-node",
        worker,
        "--platform",
        "opensandbox_batch",
    ],
    text=True,
)
Path("/root/preserve/smokes/opensandbox_batch_inspect.json").write_text(inspect)
d = json.loads(inspect)
assert d.get("ok") is True, d
assert d.get("placement_ok") is True, d
req = d.get("requests") or {}
lim = d.get("limits") or {}
if not req or not lim:
    for c in d.get("containers") or []:
        req = req or (c.get("requests") or {})
        lim = lim or (c.get("limits") or {})
if not req or not lim:
    for key_req, key_lim in (("cpu_request", "cpu_limit"), ("memory_request", "memory_limit")):
        if d.get(key_req) is not None:
            req[key_req] = d.get(key_req)
        if d.get(key_lim) is not None:
            lim[key_lim] = d.get(key_lim)
assert req, f"missing resource requests in inspect: {json.dumps(d)[:800]}"
assert lim, f"missing resource limits in inspect: {json.dumps(d)[:800]}"
print("batch_resources", {"requests": req, "limits": lim, "qos": d.get("qos")})

cleaned = False
err = None
for meth in ("kill", "delete", "close"):
    fn = getattr(sb, meth, None)
    if callable(fn):
        try:
            fn()
            cleaned = True
            print("batch_cleanup_method", meth)
            break
        except Exception as exc:  # noqa: BLE001
            err = exc
assert cleaned, f"sandbox cleanup failed: {err!r}"
deadline = time.time() + 90
gone = False
while time.time() < deadline:
    p = subprocess.run(
        ["kubectl", "-n", pod_ns, "get", "pod", pod_name],
        capture_output=True,
        text=True,
    )
    if p.returncode != 0:
        gone = True
        break
    time.sleep(3)
still_cr = False
for kind in ("batchsandboxes.batch.opensandbox.io", "batchsandboxes", "sandboxes"):
    p = subprocess.run(
        ["kubectl", "-n", ns, "get", kind, sid], capture_output=True, text=True
    )
    if p.returncode == 0:
        still_cr = True
        break
assert gone or (not still_cr), f"cleanup incomplete gone={gone} still_cr={still_cr} sid={sid}"
print("BATCH_SMOKE_OK")
PY
test -f /root/preserve/smokes/opensandbox_batch_inspect.json || {
  echo "FAIL: batch inspect json missing — fail closed"
  exit 1
}
python3 - <<'PY'
import json
from pathlib import Path
p = Path("/root/preserve/smokes/opensandbox_batch_inspect.json")
assert p.is_file(), "batch inspect json missing — fail closed"
d = json.loads(p.read_text())
assert d.get("ok") is True, d
assert d.get("placement_ok") is True, d
print("BATCH_INSPECT_OK", d.get("qos"))
PY
'''


def main() -> None:
    text = PATH.read_text()

    start = text.find("# 4) OpenSandbox Batch smoke")
    end = text.find("echo ALL_SMOKES_PHASE_DONE")
    if start < 0 or end < 0:
        raise SystemExit(f"batch smoke markers missing start={start} end={end}")
    text = text[:start] + BATCH_SMOKE + text[end:]

    old_greps = (
        'grep -q NP_SMOKE_OK "$EVID/platform_smokes.log" || fail "native pod smoke failed"\n'
        'grep -q AS_SMOKE_OK "$EVID/platform_smokes.log" || fail "agent sandbox smoke failed"\n'
        'grep -q SUBSTRATE_SMOKE_OK "$EVID/platform_smokes.log" || fail "substrate smoke failed"\n'
        'grep -q ALL_SMOKES_PHASE_DONE "$EVID/platform_smokes.log" || fail "platform smokes incomplete"'
    )
    new_greps = (
        'grep -q NP_SMOKE_OK "$EVID/platform_smokes.log" || fail "native pod smoke failed"\n'
        'grep -q AS_SMOKE_OK "$EVID/platform_smokes.log" || fail "agent sandbox smoke failed"\n'
        'grep -q SUBSTRATE_SMOKE_OK "$EVID/platform_smokes.log" || fail "substrate smoke failed"\n'
        'grep -q BATCH_SMOKE_OK "$EVID/platform_smokes.log" || fail "opensandbox batch smoke failed"\n'
        'grep -q BATCH_INSPECT_OK "$EVID/platform_smokes.log" || fail "opensandbox batch inspect missing"\n'
        'grep -q ALL_SMOKES_PHASE_DONE "$EVID/platform_smokes.log" || fail "platform smokes incomplete"'
    )
    if old_greps not in text:
        raise SystemExit("smoke greps not found")
    text = text.replace(old_greps, new_greps, 1)

    # Soft preflight rsync → fail closed
    text = text.replace(
        'rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/effective_platform_config.json" '
        '"root@$CP:/root/preserve/preflight/" "$EVID/preflight/" || true',
        'rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/effective_platform_config.json" '
        '"root@$CP:/root/preserve/preflight/" "$EVID/preflight/" '
        '|| fail "preflight preserve rsync failed"',
    )

    # Insert durable preserve probe after image_host_preflight_ok / before platform_smokes
    probe = r'''
# --- Durable preserve probe: write on CP, confirm identical on frontend ---
say "phase=durable_preserve_probe"
PROBE_TOKEN="preserve_probe_${JOB_ID}_$(date -u +%Y%m%dT%H%M%SZ)_$RANDOM"
"${SSH[@]}" "root@$CP" "bash -s" <<EOF || fail "CP preserve probe write failed"
set -euo pipefail
mkdir -p /root/preserve/durable_probe /home/bjin/preserve/scenario_a_formal_vm_prep_probe 2>/dev/null || true
# Prefer NFS/home mount if present; always also write under /root/preserve for rsync
PROBE_BODY="token=$PROBE_TOKEN
git_sha=$GIT_SHA
tools_sha=$TOOLS_SHA
job=$JOB_ID
host=\$(hostname)
at=\$(date -Is)
"
echo "\$PROBE_BODY" > /root/preserve/durable_probe/probe.txt
sha256sum /root/preserve/durable_probe/probe.txt | tee /root/preserve/durable_probe/probe.sha256
# If frontend home is mounted on CP (G5K NFS), mirror there too
if [[ -d /home/bjin/preserve ]]; then
  mkdir -p /home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/durable_probe
  cp -a /root/preserve/durable_probe/probe.txt /root/preserve/durable_probe/probe.sha256 \
    /home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/durable_probe/
fi
echo PRESERVE_PROBE_WRITTEN
EOF
mkdir -p "$PRESERVE/durable_probe" "$EVID/durable_probe"
rsync -az -e "$RSYNC_SSH" "root@$CP:/root/preserve/durable_probe/" "$EVID/durable_probe/" \
  || fail "preserve probe rsync from CP failed"
cp -a "$EVID/durable_probe/." "$PRESERVE/durable_probe/" || fail "preserve probe local copy failed"
# Confirm identical contents frontend vs CP copy
FRONT_SHA=$(sha256sum "$PRESERVE/durable_probe/probe.txt" | awk '{print $1}')
EVID_SHA=$(sha256sum "$EVID/durable_probe/probe.txt" | awk '{print $1}')
CP_SHA=$(awk '{print $1}' "$EVID/durable_probe/probe.sha256")
[[ -n "$FRONT_SHA" && "$FRONT_SHA" == "$EVID_SHA" && "$FRONT_SHA" == "$CP_SHA" ]] \
  || fail "preserve probe mismatch front=$FRONT_SHA evid=$EVID_SHA cp=$CP_SHA"
grep -q "$PROBE_TOKEN" "$PRESERVE/durable_probe/probe.txt" || fail "preserve probe token missing"
say "phase=durable_preserve_probe_ok sha=$FRONT_SHA"

'''
    marker = 'say "phase=image_host_preflight_ok"\n\n# --- Platform smokes'
    if marker not in text:
        raise SystemExit("preflight_ok marker missing for preserve probe insert")
    text = text.replace(
        marker,
        'say "phase=image_host_preflight_ok"\n' + probe + "# --- Platform smokes",
        1,
    )

    # Replace PREP_COMPLETE block with walltime gate (>=6.5h remaining)
    old_complete = '''{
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
exit 0'''

    new_complete = r'''# Walltime gate: PREP_COMPLETE only if all checks passed AND >=6.5h remain
say "phase=walltime_gate"
MIN_REMAIN_SECS=$((65 * 60 / 10))  # placeholder replaced below
MIN_REMAIN_SECS=$((6 * 3600 + 1800))  # 6.5 hours
oar_line=$(oarstat -j "$JOB_ID" -f 2>/dev/null || true)
state=$(printf '%s\n' "$oar_line" | awk -F'= ' '/^[[:space:]]*state =/{print $2; exit}')
[[ "$state" == "Running" ]] || fail "OAR state is $state (want Running) at prep completion"
# Prefer stopTime - now; fall back to walltime remaining fields
remain_secs=$("${SSH[@]}" "root@$CP" 'bash -s' <<'EOF' || true
python3 - <<'PY'
import datetime, os, subprocess, re
# local oarstat from frontend is more reliable; this remote block unused
print(0)
PY
EOF
)
# Compute remaining walltime on frontend via oarstat
remain_secs=$(python3 - <<'PY'
import datetime, re, subprocess, sys
job = """''' + '''$JOB_ID''' + r'''""".strip()
out = subprocess.check_output(["oarstat", "-j", job, "-f"], text=True)
fields = {}
for line in out.splitlines():
    m = re.match(r"\s*(\w+)\s*=\s*(.*)$", line)
    if m:
        fields[m.group(1)] = m.group(2).strip()
state = fields.get("state", "")
if state != "Running":
    print(f"NOT_RUNNING:{state}", file=sys.stderr)
    print(0)
    raise SystemExit(0)
# stopTime like "2026-12-16 21:02:01"
stop = fields.get("stopTime") or fields.get("scheduledStop") or ""
now = datetime.datetime.now()
remain = None
for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
    try:
        stop_dt = datetime.datetime.strptime(stop, fmt)
        remain = int((stop_dt - now).total_seconds())
        break
    except Exception:
        pass
if remain is None:
    # walltime = H:M:S from start; use startTime if present
    wt = fields.get("walltime", "0:0:0")
    parts = [int(x) for x in wt.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    total = parts[0] * 3600 + parts[1] * 60 + parts[2]
    start = fields.get("startTime") or fields.get("startedTime") or ""
    try:
        start_dt = datetime.datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
        remain = total - int((now - start_dt).total_seconds())
    except Exception:
        remain = total
print(max(0, int(remain)))
PY
)
say "oar_remaining_secs=$remain_secs min_required=$MIN_REMAIN_SECS"
if [[ "${remain_secs:-0}" -lt "$MIN_REMAIN_SECS" ]]; then
  {
    echo "status=PREP_PASSED_BUT_INSUFFICIENT_WALLTIME"
    echo "approve_repeats=0"
    echo "oar_job=$JOB_ID"
    echo "remaining_secs=$remain_secs"
    echo "required_secs=$MIN_REMAIN_SECS"
    echo "formal_matrix_launched=0"
    echo "at=$(date -Is)"
  } | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
  fail "insufficient OAR walltime remaining (${remain_secs}s < ${MIN_REMAIN_SECS}s); not emitting PREP_COMPLETE"
fi

{
  echo "status=PREP_COMPLETE_AWAITING_APPROVE_REPEATS"
  echo "approve_repeats=0"
  echo "oar_job=$JOB_ID"
  echo "execution_sha=$GIT_SHA"
  echo "tools_sha=$TOOLS_SHA"
  echo "cp=$CP"
  echo "worker=$WORKER_NODE"
  echo "preserve=$PRESERVE"
  echo "remaining_secs=$remain_secs"
  echo "formal_matrix_launched=0"
  echo "at=$(date -Is)"
} | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
say "phase=prep_complete APPROVE_REPEATS=0 formal_matrix_not_launched remaining_secs=$remain_secs"
exit 0'''

    # Fix the broken JOB_ID interpolation in new_complete - build cleanly
    new_complete = r'''# Walltime gate: PREP_COMPLETE only if all host checks passed AND >=6.5h remain
say "phase=walltime_gate"
MIN_REMAIN_SECS=$((6 * 3600 + 1800))  # 6.5 hours
remain_secs=$(JOB_ID="$JOB_ID" python3 - <<'PY'
import datetime, os, re, subprocess, sys
job = os.environ["JOB_ID"]
out = subprocess.check_output(["oarstat", "-j", job, "-f"], text=True)
fields = {}
for line in out.splitlines():
    m = re.match(r"\s*(\w+)\s*=\s*(.*)$", line)
    if m:
        fields[m.group(1)] = m.group(2).strip()
state = fields.get("state", "")
if state != "Running":
    print(f"NOT_RUNNING:{state}", file=sys.stderr)
    print(0)
    raise SystemExit(0)
stop = fields.get("stopTime") or fields.get("scheduledStop") or ""
now = datetime.datetime.now()
remain = None
try:
    stop_dt = datetime.datetime.strptime(stop, "%Y-%m-%d %H:%M:%S")
    remain = int((stop_dt - now).total_seconds())
except Exception:
    wt = fields.get("walltime", "0:0:0")
    parts = [int(x) for x in wt.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    total = parts[0] * 3600 + parts[1] * 60 + parts[2]
    start = fields.get("startTime") or ""
    try:
        start_dt = datetime.datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
        remain = total - int((now - start_dt).total_seconds())
    except Exception:
        remain = total
print(max(0, int(remain or 0)))
PY
)
say "oar_remaining_secs=$remain_secs min_required=$MIN_REMAIN_SECS"
if [[ "${remain_secs:-0}" -lt "$MIN_REMAIN_SECS" ]]; then
  {
    echo "status=PREP_PASSED_BUT_INSUFFICIENT_WALLTIME"
    echo "approve_repeats=0"
    echo "oar_job=$JOB_ID"
    echo "remaining_secs=$remain_secs"
    echo "required_secs=$MIN_REMAIN_SECS"
    echo "formal_matrix_launched=0"
    echo "at=$(date -Is)"
  } | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
  fail "insufficient OAR walltime remaining (${remain_secs}s < ${MIN_REMAIN_SECS}s); not emitting PREP_COMPLETE"
fi

{
  echo "status=PREP_COMPLETE_AWAITING_APPROVE_REPEATS"
  echo "approve_repeats=0"
  echo "oar_job=$JOB_ID"
  echo "execution_sha=$GIT_SHA"
  echo "tools_sha=$TOOLS_SHA"
  echo "cp=$CP"
  echo "worker=$WORKER_NODE"
  echo "preserve=$PRESERVE"
  echo "remaining_secs=$remain_secs"
  echo "formal_matrix_launched=0"
  echo "at=$(date -Is)"
} | tee "$EVID/CAMPAIGN_STATUS.txt" "$PRESERVE/CAMPAIGN_STATUS.txt"
say "phase=prep_complete APPROVE_REPEATS=0 formal_matrix_not_launched remaining_secs=$remain_secs"
exit 0'''

    if old_complete not in text:
        raise SystemExit("PREP_COMPLETE block not found")
    text = text.replace(old_complete, new_complete, 1)

    # Auth audit preserve soft fail → hard
    text = text.replace(
        '''rsync -az -e "$RSYNC_SSH" \\
  "root@$CP:/root/preserve/original_gate_hashes_cp.txt" \\
  "root@$CP:/root/preserve/matrix_auth_dry_run.log" \\
  "root@$CP:/root/preserve/matrix_auth_dry_run_approve0.log" \\
  "root@$CP:/root/preserve/python_version.txt" \\
  "$EVID/" || true''',
        '''rsync -az -e "$RSYNC_SSH" \\
  "root@$CP:/root/preserve/original_gate_hashes_cp.txt" \\
  "root@$CP:/root/preserve/matrix_auth_dry_run.log" \\
  "root@$CP:/root/preserve/matrix_auth_dry_run_approve0.log" \\
  "root@$CP:/root/preserve/python_version.txt" \\
  "$EVID/" || fail "auth audit preserve rsync failed"''',
    )

    PATH.write_text(text)
    print("patched", PATH)


if __name__ == "__main__":
    main()
