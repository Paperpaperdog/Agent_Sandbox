#!/usr/bin/env bash
# Minimal Substrate smoke on control plane. Exit non-zero on any failure.
set -euo pipefail
export KUBECONFIG=${KUBECONFIG:-/etc/kubernetes/admin.conf}
export PATH=/usr/local/go/bin:/root/sandbox-platforms/substrate/bin:/usr/local/bin:${PATH}
export PYTHONPATH=${PYTHONPATH:-/root/Agent_Sandbox}
cd /root/Agent_Sandbox

export CONFIG=${CONFIG:-benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml}
export OUT=${SMOKE_OUT:-results/substrate_smoke_$(date -u +%Y%m%dT%H%M%SZ)}
export PRESERVE_DIR=${PRESERVE_DIR:?PRESERVE_DIR required}
export GIT_SHA=${GIT_SHA:?GIT_SHA required}
mkdir -p "$OUT" "$PRESERVE_DIR"

python3 - <<'PY'
import json, os, shutil, sys, time, yaml
from pathlib import Path

from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.adapters.workload_launch import GHCR_STATUS_API_IMAGE
from benchmark.validation.gate import git_head_sha

root = Path("/root/Agent_Sandbox")
cfg = yaml.safe_load(Path(os.environ["CONFIG"]).read_text()) or {}
wl = cfg.get("workload") or {}
image = str(wl.get("image") or GHCR_STATUS_API_IMAGE)
expected = str(wl.get("trace_sha256") or "").strip()
git_sha = (os.environ.get("GIT_SHA") or "").strip() or git_head_sha(root)
tree_sha = git_head_sha(root)
out = Path(os.environ["OUT"])
preserve = Path(os.environ["PRESERVE_DIR"])
out.mkdir(parents=True, exist_ok=True)
report = {
    "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "git_sha_env": git_sha,
    "git_sha_tree": tree_sha,
    "image": image,
    "expected_trace_sha256": expected,
    "out": str(out),
}

def fail(msg: str, code: int = 1) -> None:
    report["ok"] = False
    report["error"] = msg
    report["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (out / "smoke_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    raise SystemExit(code)

if tree_sha and git_sha and tree_sha != git_sha:
    fail(f"GIT_SHA mismatch env={git_sha} tree={tree_sha}", 2)
if not expected:
    fail("trace_sha256 missing from config", 2)

adapter = SubstrateAdapter(
    image=image,
    digest_label=str(
        wl.get("provenance_label")
        or cfg.get("provenance_label")
        or "ghcr_public_rebuilt_status_api_v1"
    ),
    kubeconfig=os.environ.get("KUBECONFIG"),
    allow_auto_resume_sandbox=False,
)
handle = None
try:
    handle = adapter.acquire(
        {
            "image": image,
            "trace_sha256": expected,
            "resources": cfg.get("resources") or {},
            "container_command": wl.get("container_command"),
        }
    )
    report["acquire"] = {
        "identity": handle.identity,
        "actor": handle.meta.get("actor"),
        "actor_uid": handle.meta.get("actor_uid"),
        "assigned_node": handle.meta.get("assigned_node"),
        "base_url": handle.meta.get("base_url"),
    }
    health = adapter.health(handle)
    report["health"] = health
    if health.get("failure_class") == "transport_failure":
        raise RuntimeError(f"health transport failure: {health}")

    trace = adapter.verify_trace_sha256(handle, expected)
    report["trace_sha256_verify"] = trace
    if not trace.get("ok"):
        raise RuntimeError(f"trace verify failed: {trace}")

    job = adapter.execute_range(handle, 1, 4)
    report["replay_submit"] = {"job_id": job.job_id, "start": 1, "end": 4}
    deadline = time.time() + 600
    terminal = None
    while time.time() < deadline:
        st = adapter.status(handle, job)
        status = str(st.get("status") or "").upper()
        if status in {"SUCCEEDED", "SUCCESS", "COMPLETED", "FAILED", "ERROR"}:
            terminal = st
            break
        if "exit_code" in st and "completed_step" in st:
            terminal = st
            break
        time.sleep(2)
    if terminal is None:
        raise RuntimeError("replay status timeout")
    report["replay_terminal"] = terminal
    if "exit_code" not in terminal or "completed_step" not in terminal:
        raise RuntimeError(
            f"replay_exit_status_unavailable: expected exit_code and completed_step in {terminal}"
        )
    exit_code = int(terminal["exit_code"])
    completed_step = int(terminal["completed_step"])
    if exit_code != 0 or completed_step != 4:
        raise RuntimeError(
            f"replay failed exit_code={exit_code} completed_step={completed_step}"
        )
    report["completed_steps_check"] = {
        "exit_code": exit_code,
        "completed_step": completed_step,
        "ok": True,
    }

    life = adapter.observe_lifecycle(handle)
    report["lifecycle"] = life
    if not life.get("exists"):
        raise RuntimeError(f"lifecycle missing: {life}")
    sample = adapter.sample_resources(handle)
    report["resource_sample"] = sample
    if sample.get("unavailable_reason") and not any(
        k in sample for k in ("cpu_usage_seconds", "memory_bytes", "cgroup_path")
    ):
        report["resource_warning"] = sample.get("unavailable_reason")

    reclaim = adapter.release_with_reclaim(handle)
    handle = None
    report["cleanup"] = reclaim
    if not reclaim.get("logical_deleted"):
        raise RuntimeError(f"logical delete failed: {reclaim}")
    report["ok"] = True
except Exception as exc:
    report["ok"] = False
    report["error"] = str(exc)
    if handle is not None:
        try:
            report["cleanup_on_error"] = adapter.release_with_reclaim(handle)
        except Exception as cleanup_exc:  # noqa: BLE001
            report["cleanup_on_error"] = {"error": str(cleanup_exc)}
    report["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (out / "smoke_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    # still attempt preserve of failure evidence
    dest = preserve / out.name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(out, dest)
    raise SystemExit(1)

report["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
(out / "smoke_report.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
dest = preserve / out.name
if dest.exists():
    shutil.rmtree(dest)
shutil.copytree(out, dest)
shutil.copy2(out / "smoke_report.json", preserve / f"{out.name}.smoke_report.json")
if not (dest / "smoke_report.json").is_file():
    raise SystemExit("PRESERVE_FAILED smoke")
print("PRESERVED", dest)
if not report.get("ok"):
    raise SystemExit(1)
PY
