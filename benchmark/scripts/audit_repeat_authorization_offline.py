#!/usr/bin/env python3
"""End-to-end offline audit of Scenario A repeat authorization launch path.

Does not launch cells, create OAR reservations, or leave APPROVE_REPEATS enabled.
Exercises the same gate checks the matrix script uses, including negative cases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping


REPO = Path(__file__).resolve().parents[2]
DEFAULT_AGG = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "aggregate_offline_20261215/aggregate_campaign_gate.json"
)
DEFAULT_VM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json"
)
DEFAULT_BM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json"
)
EXPECTED_IMAGE = (
    "ghcr.io/natynaro/sweperf-django-11099@"
    "sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52"
)
EXPECTED_CONFIG = "9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6"
EXPECTED_TRACE = "67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a"
EXPECTED_IDLE = 243
EXPECTED_PYTHON = "3.14.11"
VM_SHA = "44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8"
FAST_SHA = "55a10e0cddec365694a1b29a03ebe07370225184"


def _run(cmd: List[str], *, cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
    )


def _check_schema_recognition() -> Dict[str, Any]:
    from benchmark.validation.gate import (
        AGGREGATE_GATE_SCHEMA,
        AGGREGATE_GATE_SCHEMA_EQUIVALENCE,
    )

    text = (REPO / "benchmark/scripts/run_controlled_matrix.sh").read_text()
    has_equiv_const = "AGGREGATE_GATE_SCHEMA_EQUIVALENCE" in text
    recognizes = (
        "schema in (AGGREGATE_GATE_SCHEMA, AGGREGATE_GATE_SCHEMA_EQUIVALENCE)"
        in text
    )
    return {
        "ok": recognizes and has_equiv_const,
        "imports_equivalence_schema_constant": has_equiv_const,
        "membership_check_present": recognizes,
        "exact_schema": AGGREGATE_GATE_SCHEMA,
        "equivalence_schema": AGGREGATE_GATE_SCHEMA_EQUIVALENCE,
    }


def _verify_python_and_lock() -> Dict[str, Any]:
    req = REPO / "benchmark/requirements.txt"
    req_lines = [
        ln.strip()
        for ln in req.read_text().splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    py_ver = platform.python_version()
    exe = sys.executable
    missing_pkgs: List[str] = []
    mismatched: List[str] = []
    installed: Dict[str, str] = {}
    try:
        import importlib.metadata as md

        for line in req_lines:
            if "==" not in line:
                continue
            name, ver = line.split("==", 1)
            name = name.strip()
            ver = ver.strip()
            try:
                have = md.version(name)
                installed[name] = have
                if have != ver:
                    mismatched.append(f"{name}:have={have}:want={ver}")
            except md.PackageNotFoundError:
                missing_pkgs.append(name)
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "reasons": [f"env_probe_failed:{exc}"]}

    reasons: List[str] = []
    if py_ver != EXPECTED_PYTHON:
        reasons.append(
            f"python_version_mismatch:have={py_ver}:want={EXPECTED_PYTHON}"
        )
    if "opensandbox==1.3.0" not in req_lines:
        reasons.append("requirements_missing_opensandbox_1_3_0")
    reasons.extend(f"dep_missing:{n}" for n in missing_pkgs)
    reasons.extend(f"dep_mismatch:{m}" for m in mismatched)
    return {
        "ok": not reasons,
        "reasons": reasons,
        "python_executable": exe,
        "python_version": py_ver,
        "expected_python": EXPECTED_PYTHON,
        "requirements_lock_sha256": hashlib.sha256(req.read_bytes()).hexdigest(),
        "requirements_pins": req_lines,
        "installed": installed,
        "note": (
            "Formal repeats require CPython 3.14.11 and an exact lock match on "
            "the execution host; audit-host mismatches are blockers for launching "
            "from this machine, not for the gate artifacts themselves."
        ),
    }


def _gate_kwargs(execution_sha: str, stratum: str, gate_paths: Mapping[str, Path]) -> dict:
    return {
        "git_sha": execution_sha,
        "image": EXPECTED_IMAGE,
        "config_digest": EXPECTED_CONFIG,
        "trace_sha256": EXPECTED_TRACE,
        "idle_duration_s": EXPECTED_IDLE,
        "repeat_stratum": stratum,
        "repeat_platforms": (
            ["native_pod", "substrate", "agent_sandbox", "opensandbox_batch"]
            if stratum == "vm"
            else ["opensandbox_fast"]
        ),
        "repo": REPO,
        "original_gate_paths": {
            "vm_stratum_gate.json": gate_paths["vm"],
            "bare_metal_stratum_gate.json": gate_paths["bm"],
        },
    }


def _matrix_dry_run(
    *,
    execution_repo: Path,
    stratum: str,
    platforms: str,
    approve: str,
    git_sha_override: str | None = None,
    gate: Path,
    vm_gate: Path,
    bm_gate: Path,
    tamper_gate: Path | None = None,
) -> Dict[str, Any]:
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(REPO),
            "APPROVE_REPEATS": approve,
            "VALIDATION_GATE_REPORT": str(tamper_gate or gate),
            "ORIGINAL_VM_GATE": str(vm_gate),
            "ORIGINAL_BM_GATE": str(bm_gate),
            "STRATUM_HOST_CLASS": stratum,
            "EXECUTION_REPO": str(execution_repo),
            "PLATFORMS": platforms,
            "MODES": "reference idle",
            "CONFIG": str(
                execution_repo
                / "benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml"
            ),
            "DRY_RUN": "1",
            "REQUIRE_PRESERVE": "0",
            "OUT_ROOT": str(
                Path(tempfile.mkdtemp(prefix=f"matrix_dry_{stratum}_"))
            ),
        }
    )
    if git_sha_override is not None:
        env["GIT_SHA"] = git_sha_override
    else:
        env.pop("GIT_SHA", None)
    # Placeholder credentials so the preflight credential gate can pass under
    # DRY_RUN without contacting OpenSandbox (cells are not executed).
    env.setdefault("OPEN_SANDBOX_API_KEY", "dry-run-not-a-secret")
    env.setdefault("OPEN_SANDBOX_DOMAIN", "127.0.0.1:9")
    env.setdefault("OPENSANDBOX_FAST_TEMPLATE_ID", "dry-run-template")
    script = REPO / "benchmark/scripts/run_controlled_matrix.sh"
    proc = _run(["bash", str(script), "pilot", "2"], cwd=execution_repo, env=env)
    return {
        "returncode": proc.returncode,
        "stdout_tail": (proc.stdout or "")[-2000:],
        "stderr_tail": (proc.stderr or "")[-2000:],
        "ok_exit": proc.returncode == 0,
    }


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--aggregate-gate", type=Path, default=DEFAULT_AGG)
    parser.add_argument("--vm-gate", type=Path, default=DEFAULT_VM_GATE)
    parser.add_argument("--bm-gate", type=Path, default=DEFAULT_BM_GATE)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_AGG.parent / "launch_path_audit",
    )
    args = parser.parse_args(argv)

    sys.path.insert(0, str(args.repo))
    from benchmark.validation.gate import (
        AGGREGATE_GATE_SCHEMA_EQUIVALENCE,
        resolve_execution_git_sha,
        verify_aggregate_campaign_gate,
    )
    from benchmark.validation.stratum_equivalence import (
        reverify_equivalence_document,
        verify_stratum_code_equivalence,
    )

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cases: Dict[str, Any] = {}
    blockers: List[str] = []

    # 1. Schema recognition in matrix script.
    schema = _check_schema_recognition()
    cases["matrix_recognizes_equivalence_schema"] = schema
    if not schema["ok"]:
        blockers.append("matrix_script_missing_equivalence_schema_recognition")

    agg = json.loads(args.aggregate_gate.read_text())
    if agg.get("schema") != AGGREGATE_GATE_SCHEMA_EQUIVALENCE:
        blockers.append("aggregate_gate_schema_unexpected")
    if agg.get("approve_repeats") is True:
        blockers.append("aggregate_approve_repeats_true")

    gate_paths = {"vm": args.vm_gate, "bm": args.bm_gate}

    # 2–3. Git-object equivalence + bound original gate hashes.
    cert = (agg.get("stratum_code_equivalence") or {}).get("certificate") or {}
    live = verify_stratum_code_equivalence(
        repo=args.repo, older_sha=FAST_SHA, newer_sha=VM_SHA, require_approved_pair=True
    )
    reverify = reverify_equivalence_document(
        cert,
        repo=args.repo,
        original_gate_paths={
            "vm_stratum_gate.json": args.vm_gate,
            "bare_metal_stratum_gate.json": args.bm_gate,
        },
    )
    cases["git_object_equivalence"] = {
        "ok": live.ok and reverify.ok,
        "live_reasons": live.reasons,
        "reverify_reasons": reverify.reasons,
        "fast_sha": FAST_SHA,
        "vm_sha": VM_SHA,
        "original_gate_hashes": cert.get("original_gate_file_sha256"),
    }
    if not (live.ok and reverify.ok):
        blockers.append("equivalence_reverify_failed")

    # 4. Positive authorization checks (simulated execution SHAs).
    vm_ok = verify_aggregate_campaign_gate(
        args.aggregate_gate, **_gate_kwargs(VM_SHA, "vm", gate_paths)
    )
    fast_ok = verify_aggregate_campaign_gate(
        args.aggregate_gate, **_gate_kwargs(FAST_SHA, "bare_metal", gate_paths)
    )
    cases["positive_vm_authorization"] = {
        "ok": vm_ok.ok,
        "reasons": vm_ok.reasons,
        "execution_sha": VM_SHA,
    }
    cases["positive_fast_authorization"] = {
        "ok": fast_ok.ok,
        "reasons": fast_ok.reasons,
        "execution_sha": FAST_SHA,
    }
    if not vm_ok.ok:
        blockers.append("positive_vm_authorization_failed")
    if not fast_ok.ok:
        blockers.append("positive_fast_authorization_failed")

    # 5. Negative: wrong execution SHA / tool SHA / mixed / unauthorized / tamper.
    tool_sha = str(agg.get("verification_tool_git_sha") or "")
    head, _ = resolve_execution_git_sha(repo=args.repo)
    wrong_vm = verify_aggregate_campaign_gate(
        args.aggregate_gate, **_gate_kwargs(FAST_SHA, "vm", gate_paths)
    )
    wrong_fast = verify_aggregate_campaign_gate(
        args.aggregate_gate, **_gate_kwargs(VM_SHA, "bare_metal", gate_paths)
    )
    tool_as_exec = verify_aggregate_campaign_gate(
        args.aggregate_gate,
        **_gate_kwargs(tool_sha or head, "vm", gate_paths),
    )
    mixed = verify_aggregate_campaign_gate(
        args.aggregate_gate,
        git_sha=VM_SHA,
        image=EXPECTED_IMAGE,
        config_digest=EXPECTED_CONFIG,
        trace_sha256=EXPECTED_TRACE,
        idle_duration_s=EXPECTED_IDLE,
        repeat_stratum="vm",
        repeat_platforms=[
            "native_pod",
            "substrate",
            "agent_sandbox",
            "opensandbox_batch",
            "opensandbox_fast",
        ],
        repo=args.repo,
        original_gate_paths={
            "vm_stratum_gate.json": args.vm_gate,
            "bare_metal_stratum_gate.json": args.bm_gate,
        },
    )
    # Tampered evidence: flip certificate ok / break gate hash.
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        tampered = json.loads(args.aggregate_gate.read_text())
        cert2 = dict((tampered.get("stratum_code_equivalence") or {}).get("certificate") or {})
        cert2["ok"] = True
        hashes = dict(cert2.get("original_gate_file_sha256") or {})
        hashes["vm_stratum_gate.json"] = "0" * 64
        cert2["original_gate_file_sha256"] = hashes
        tampered["stratum_code_equivalence"]["certificate"] = cert2
        tamper_path = td_path / "tampered_aggregate.json"
        tamper_path.write_text(json.dumps(tampered))
        tampered_result = verify_aggregate_campaign_gate(
            tamper_path, **_gate_kwargs(VM_SHA, "vm", gate_paths)
        )

    unauthorized = _matrix_dry_run(
        execution_repo=args.repo,
        stratum="vm",
        platforms="native_pod substrate agent_sandbox opensandbox_batch",
        approve="0",
        gate=args.aggregate_gate,
        vm_gate=args.vm_gate,
        bm_gate=args.bm_gate,
    )

    # Worktrees at experimental tips for true E2E dry-runs (tools from REPO).
    wt_root = out_dir / "worktrees"
    wt_root.mkdir(exist_ok=True)
    wt_vm = wt_root / "exec_vm_44228aa"
    wt_fast = wt_root / "exec_fast_55a10e0"
    for path, sha in ((wt_vm, VM_SHA), (wt_fast, FAST_SHA)):
        if path.exists():
            continue
        proc = _run(
            ["git", "-C", str(args.repo), "worktree", "add", "--detach", str(path), sha]
        )
        if proc.returncode != 0:
            blockers.append(f"worktree_add_failed:{sha}:{proc.stderr.strip()}")

    matrix_vm = None
    matrix_fast = None
    matrix_spoof = None
    if wt_vm.exists() and (wt_vm / "benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml").exists():
        matrix_vm = _matrix_dry_run(
            execution_repo=wt_vm,
            stratum="vm",
            platforms="native_pod substrate agent_sandbox opensandbox_batch",
            approve="1",
            gate=args.aggregate_gate,
            vm_gate=args.vm_gate,
            bm_gate=args.bm_gate,
        )
        matrix_spoof = _matrix_dry_run(
            execution_repo=wt_vm,
            stratum="vm",
            platforms="native_pod substrate agent_sandbox opensandbox_batch",
            approve="1",
            git_sha_override=FAST_SHA,
            gate=args.aggregate_gate,
            vm_gate=args.vm_gate,
            bm_gate=args.bm_gate,
        )
    if wt_fast.exists() and (
        wt_fast / "benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml"
    ).exists():
        matrix_fast = _matrix_dry_run(
            execution_repo=wt_fast,
            stratum="bare_metal",
            platforms="opensandbox_fast",
            approve="1",
            gate=args.aggregate_gate,
            vm_gate=args.vm_gate,
            bm_gate=args.bm_gate,
        )

    cases["negatives"] = {
        "wrong_sha_for_vm_refused": (not wrong_vm.ok),
        "wrong_sha_for_vm_reasons": wrong_vm.reasons,
        "wrong_sha_for_fast_refused": (not wrong_fast.ok),
        "wrong_sha_for_fast_reasons": wrong_fast.reasons,
        "tool_sha_as_execution_refused": (not tool_as_exec.ok),
        "tool_sha_as_execution_reasons": tool_as_exec.reasons,
        "mixed_strata_refused": (not mixed.ok),
        "mixed_strata_reasons": mixed.reasons,
        "tampered_evidence_refused": (not tampered_result.ok),
        "tampered_evidence_reasons": tampered_result.reasons,
        "approve_repeats_0_matrix_refused": (not unauthorized["ok_exit"]),
        "approve_repeats_0_stderr": unauthorized["stderr_tail"],
        "git_sha_spoof_matrix_refused": (
            None if matrix_spoof is None else (not matrix_spoof["ok_exit"])
        ),
        "git_sha_spoof_stderr": None if matrix_spoof is None else matrix_spoof["stderr_tail"],
    }
    for key, ok in (
        ("wrong_sha_for_vm_refused", not wrong_vm.ok),
        ("wrong_sha_for_fast_refused", not wrong_fast.ok),
        ("tool_sha_as_execution_refused", not tool_as_exec.ok),
        ("mixed_strata_refused", not mixed.ok),
        ("tampered_evidence_refused", not tampered_result.ok),
        ("approve_repeats_0_matrix_refused", not unauthorized["ok_exit"]),
    ):
        if not ok:
            blockers.append(f"negative_case_failed:{key}")
    if matrix_spoof is not None and matrix_spoof["ok_exit"]:
        blockers.append("negative_case_failed:git_sha_spoof_matrix_refused")

    cases["matrix_e2e_dry_run_vm"] = matrix_vm
    cases["matrix_e2e_dry_run_fast"] = matrix_fast
    if matrix_vm is not None and not matrix_vm["ok_exit"]:
        blockers.append("matrix_e2e_vm_dry_run_failed")
    if matrix_fast is not None and not matrix_fast["ok_exit"]:
        blockers.append("matrix_e2e_fast_dry_run_failed")

    # 6. Python / lock probe on this host.
    env_probe = _verify_python_and_lock()
    cases["python_and_requirements_lock"] = env_probe
    if not env_probe["ok"]:
        blockers.append("execution_host_python_or_lock_mismatch")

    host_runtime_blockers = [
        b for b in blockers if b == "execution_host_python_or_lock_mismatch"
    ]
    launch_path_blockers = [b for b in blockers if b not in host_runtime_blockers]
    launch_path_ready = not launch_path_blockers
    host_ready = not host_runtime_blockers
    ready = launch_path_ready and host_ready
    summary = {
        "schema": "scenario_a_repeat_launch_path_audit_v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "authorization_launch_path_ready": launch_path_ready,
        "audit_host_runtime_ready": host_ready,
        "ready_for_formal_repeat_authorization": ready,
        "approve_repeats_still_disabled": True,
        "blockers": blockers,
        "launch_path_blockers": launch_path_blockers,
        "audit_host_runtime_blockers": host_runtime_blockers,
        "cases": cases,
        "distinguished_shas": {
            "experimentally_validated_vm_sha": VM_SHA,
            "experimentally_validated_fast_sha": FAST_SHA,
            "verification_tool_git_sha": tool_sha,
            "audit_host_head": head,
        },
        "verdict": (
            "READY_PENDING_HUMAN_APPROVE_REPEATS"
            if ready
            else (
                "LAUNCH_PATH_READY_AUDIT_HOST_RUNTIME_NOT_READY"
                if launch_path_ready and not host_ready
                else "NOT_READY_LAUNCH_PATH_BLOCKERS"
            )
        ),
        "note": (
            "Formal repeats must run on a host with CPython 3.14.11 and an exact "
            "requirements lock match. This audit host may differ; launch-path "
            "readiness is reported separately from audit-host runtime readiness."
        ),
    }
    (out_dir / "launch_path_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
