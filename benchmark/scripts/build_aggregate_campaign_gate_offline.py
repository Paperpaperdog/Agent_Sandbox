#!/usr/bin/env python3
"""Build the Scenario A aggregate campaign gate offline from preserved strata.

Does not relaunch experiments, rewrite original stratum gates, create OAR
reservations, or enable APPROVE_REPEATS. Fail-closed on missing evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping


REPO = Path(__file__).resolve().parents[2]

DEFAULT_BM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json"
)
DEFAULT_VM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json"
)
DEFAULT_BM_ROOT = DEFAULT_BM_GATE.parent
DEFAULT_VM_ROOT = DEFAULT_VM_GATE.parent
DEFAULT_OUT = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "aggregate_offline_20261215"
)

EXPECTED_IMAGE = (
    "ghcr.io/natynaro/sweperf-django-11099@"
    "sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52"
)
EXPECTED_CONFIG = "9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6"
EXPECTED_TRACE = "67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a"
EXPECTED_IDLE = 243.0
EXPECTED_PYTHON = "3.14.11"
EXPECTED_OPENSANDBOX_SDK = "1.3.0"
APPROVED_FAST_SHA = "55a10e0cddec365694a1b29a03ebe07370225184"
APPROVED_VM_SHA = "44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text())


def _git_head(repo: Path) -> str:
    from benchmark.validation.gate import git_head_sha

    return git_head_sha(repo)


def _verify_acceptance_reports(
    *,
    bm_root: Path,
    vm_root: Path,
) -> Dict[str, Any]:
    reasons: List[str] = []
    cells: List[Dict[str, Any]] = []
    expected = [
        ("bare_metal", bm_root, "opensandbox_fast_reference_s1"),
        ("bare_metal", bm_root, "opensandbox_fast_idle_s1"),
        ("vm", vm_root, "native_pod_reference_s1"),
        ("vm", vm_root, "native_pod_idle_s1"),
        ("vm", vm_root, "substrate_reference_s1"),
        ("vm", vm_root, "substrate_idle_s1"),
        ("vm", vm_root, "agent_sandbox_reference_s1"),
        ("vm", vm_root, "agent_sandbox_idle_s1"),
        ("vm", vm_root, "opensandbox_batch_reference_s1"),
        ("vm", vm_root, "opensandbox_batch_idle_s1"),
    ]
    for stratum, root, cell in expected:
        acc_path = root / f"{cell}.acceptance.json"
        exit_path = root / f"{cell}.exit_code"
        row: Dict[str, Any] = {
            "stratum": stratum,
            "cell": cell,
            "acceptance_path": str(acc_path),
        }
        if not acc_path.exists():
            reasons.append(f"acceptance_missing:{cell}")
            cells.append(row)
            continue
        acc = _load_json(acc_path)
        row["verdict"] = acc.get("verdict")
        checks = acc.get("checks") or {}
        row["workload_correctness_ok"] = bool(
            (checks.get("workload_correctness") or {}).get("ok")
        )
        row["measurement_completeness_ok"] = bool(
            (checks.get("measurement_completeness") or {}).get("ok")
        )
        row["logical_deleted"] = checks.get("logical_deleted")
        row["physically_reclaimed"] = checks.get("physically_reclaimed")
        if acc.get("verdict") != "PASS":
            reasons.append(f"acceptance_not_pass:{cell}:{acc.get('verdict')}")
        if not row["workload_correctness_ok"]:
            reasons.append(f"correctness_incomplete:{cell}")
        if not row["measurement_completeness_ok"]:
            reasons.append(f"measurement_incomplete:{cell}")
        if checks.get("logical_deleted") is not True:
            reasons.append(f"logical_reclaim_missing:{cell}")
        if checks.get("physically_reclaimed") is not True:
            reasons.append(f"physical_reclaim_missing:{cell}")
        if exit_path.exists():
            try:
                code = int(exit_path.read_text().strip())
            except ValueError:
                code = -1
                reasons.append(f"exit_code_unreadable:{cell}")
            row["exit_code"] = code
            if code != 0:
                reasons.append(f"nonzero_exit:{cell}:{code}")
        else:
            reasons.append(f"exit_code_missing:{cell}")
        cells.append(row)
    return {"ok": not reasons, "reasons": reasons, "cells": cells}


def _extract_sdk_from_events(events_path: Path) -> str | None:
    if not events_path.exists():
        return None
    for line in events_path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            evt = json.loads(line)
        except json.JSONDecodeError:
            continue
        if evt.get("name") != "acquire":
            continue
        meta = ((evt.get("payload") or {}).get("meta") or {})
        versions = meta.get("platform_versions") or {}
        sdk = versions.get("sdk")
        if sdk:
            return str(sdk)
    return None


def _verify_runtime_environment(
    *,
    bm_root: Path,
    vm_root: Path,
    live_deploy_root: Path,
) -> Dict[str, Any]:
    reasons: List[str] = []
    evidence: Dict[str, Any] = {
        "python": {},
        "opensandbox_sdk": {},
        "requirements_lock": {},
    }

    req = REPO / "benchmark/requirements.txt"
    req_text = req.read_text() if req.exists() else ""
    evidence["requirements_lock"] = {
        "path": str(req),
        "opensandbox_pin_present": "opensandbox==1.3.0" in req_text,
        "sha256": _sha256_file(req) if req.exists() else None,
    }
    if "opensandbox==1.3.0" not in req_text:
        reasons.append("requirements_missing_opensandbox_1_3_0_pin")

    # CPython evidence from Fast run_meta + VM python_version.txt.
    py_versions: Dict[str, str] = {}
    for cell in ("opensandbox_fast_reference_s1", "opensandbox_fast_idle_s1"):
        meta_path = bm_root / cell / "run_meta.json"
        if not meta_path.exists():
            reasons.append(f"run_meta_missing:{cell}")
            continue
        meta = _load_json(meta_path)
        ver = str(meta.get("python_version") or "")
        py_versions[cell] = ver
        if ver != EXPECTED_PYTHON:
            reasons.append(f"python_version_mismatch:{cell}:{ver}")
    py_txt = live_deploy_root / "python_version.txt"
    if py_txt.exists():
        text = py_txt.read_text().strip()
        evidence["python"]["vm_python_version_txt"] = text
        if EXPECTED_PYTHON not in text:
            reasons.append(f"vm_python_version_txt_mismatch:{text}")
    else:
        reasons.append("vm_python_version_txt_missing")
        evidence["python"]["vm_python_version_txt"] = None
    evidence["python"]["fast_run_meta"] = py_versions

    # Runtime opensandbox SDK from acquire events (not lock-only).
    sdk_obs: Dict[str, str | None] = {}
    for root, cell in (
        (bm_root, "opensandbox_fast_reference_s1"),
        (bm_root, "opensandbox_fast_idle_s1"),
        (vm_root, "opensandbox_batch_reference_s1"),
        (vm_root, "opensandbox_batch_idle_s1"),
    ):
        sdk = _extract_sdk_from_events(root / cell / "events.jsonl")
        sdk_obs[cell] = sdk
        if sdk is None:
            reasons.append(f"opensandbox_sdk_runtime_evidence_missing:{cell}")
        elif sdk != EXPECTED_OPENSANDBOX_SDK:
            reasons.append(f"opensandbox_sdk_runtime_mismatch:{cell}:{sdk}")
    evidence["opensandbox_sdk"]["observed"] = sdk_obs
    evidence["opensandbox_sdk"]["expected"] = EXPECTED_OPENSANDBOX_SDK

    # Durable primary artifacts present in preserve roots.
    for label, root, names in (
        (
            "bare_metal",
            bm_root,
            ("matrix_report.json", "matrix_meta.json", "bare_metal_stratum_gate.json"),
        ),
        (
            "vm",
            vm_root,
            ("matrix_report.json", "matrix_meta.json", "vm_stratum_gate.json"),
        ),
    ):
        missing = [n for n in names if not (root / n).exists()]
        evidence.setdefault("durable_artifacts", {})[label] = {
            "root": str(root),
            "missing": missing,
        }
        for n in missing:
            reasons.append(f"durable_artifact_missing:{label}:{n}")

    return {"ok": not reasons, "reasons": reasons, "evidence": evidence}


def _write_audit_markdown(
    path: Path,
    *,
    equivalence: Mapping[str, Any],
    gate_hashes: Mapping[str, str],
    acceptance: Mapping[str, Any],
    runtime: Mapping[str, Any],
    aggregate: Mapping[str, Any],
    tool_sha: str,
) -> None:
    changed = equivalence.get("changed_paths") or []
    lines = [
        "# Scenario A stratum code-equivalence audit (implemented)",
        "",
        f"**Generated (UTC):** {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"**Equivalence policy:** `{equivalence.get('policy_version')}`",
        f"**Verification-tool Git SHA:** `{tool_sha}`",
        "",
        "This report documents Natalia-approved stratum-specific code equivalence",
        "and the offline aggregate campaign gate. Original stratum gates were",
        "**not** rewritten. Experiments were **not** re-run.",
        "`APPROVE_REPEATS` remains **0** / false.",
        "",
        "## 1. Preserved original gates (byte-for-byte)",
        "",
        "| Gate | Experimental SHA | File SHA-256 |",
        "| --- | --- | --- |",
        (
            f"| bare_metal_stratum_gate.json | `{APPROVED_FAST_SHA}` | "
            f"`{gate_hashes.get('bare_metal_stratum_gate.json')}` |"
        ),
        (
            f"| vm_stratum_gate.json | `{APPROVED_VM_SHA}` | "
            f"`{gate_hashes.get('vm_stratum_gate.json')}` |"
        ),
        "",
        "## 2. Distinguishing SHAs",
        "",
        "| Role | SHA |",
        "| --- | --- |",
        f"| Experimentally validated Fast / bare-metal | `{APPROVED_FAST_SHA}` |",
        f"| Experimentally validated VM | `{APPROVED_VM_SHA}` |",
        f"| Aggregate verification-tool commit | `{tool_sha}` |",
        "",
        "Experiments ran on the experimentally validated SHAs only.",
        "The verification-tool SHA identifies the offline builder/verifier",
        "commit and must not be described as an experimental execution SHA.",
        "",
        "## 3. Git-object equivalence",
        "",
        f"- Live ok: **{equivalence.get('ok')}**",
        f"- Ancestry verified: **{equivalence.get('ancestry_verified')}**",
        f"- Reasons: `{equivalence.get('reasons')}`",
        "",
        "### Changed paths",
        "",
        "| Status | Path | Class | git blob older | git blob newer |",
        "| --- | --- | --- | --- | --- |",
    ]
    for entry in changed:
        lines.append(
            "| {status} | `{path}` | {klass} | `{old}` | `{new}` |".format(
                status=entry.get("status"),
                path=entry.get("path"),
                klass=entry.get("allow_class"),
                old=(entry.get("git_blob_oid_older") or "")[:12],
                new=(entry.get("git_blob_oid_newer") or "")[:12],
            )
        )
    lines.extend(
        [
            "",
            "### Permitted deltas",
            "",
            "- **Runtime (only):** `benchmark/adapters/substrate.py` — WorkerPool",
            "  `template.nodeSelector` schema correction (no Fast/shared delta).",
            "- **Regression test:** `benchmark/tests/test_workload_launch.py`",
            "  (`test_workerpool_manifest_pins_node_selector_on_template`).",
            "- **Docs:** paths under `research/`.",
            "",
            "Any other addition, deletion, rename, mode change, Fast adapter,",
            "shared driver/config/lock/acceptance/measurement change fails closed.",
            "",
            "## 4. Acceptance and reclaim",
            "",
            f"- Acceptance bundle ok: **{acceptance.get('ok')}**",
            f"- Reasons: `{acceptance.get('reasons')}`",
            "",
            "## 5. Runtime environment evidence",
            "",
            f"- Runtime ok: **{runtime.get('ok')}**",
            f"- Reasons: `{runtime.get('reasons')}`",
            "",
            "CPython and `opensandbox` SDK versions were taken from preserved",
            "run metadata / acquire events, not invented from the lock file alone.",
            "",
            "## 6. Aggregate gate",
            "",
            f"- Schema: `{aggregate.get('schema')}`",
            f"- Provenance policy: `{aggregate.get('provenance_policy')}`",
            f"- gate_pass: **{aggregate.get('gate_pass')}**",
            f"- approve_repeats: **{aggregate.get('approve_repeats')}**",
            f"- Reasons: `{aggregate.get('reasons')}`",
            "",
            "## 7. Formal repeat authorization (later)",
            "",
            "1. Keep `APPROVE_REPEATS=0` until an explicit human authorization.",
            "2. Set `VALIDATION_GATE_REPORT` to this `aggregate_campaign_gate.json`.",
            "3. Re-run `verify_aggregate_campaign_gate` against a clone that",
            "   contains both experimentally validated commits; equivalence is",
            "   re-checked from Git objects (stored `ok=true` is never enough).",
            "4. Confirm the checkout used for a *future live* repeat matches the",
            "   experimentally validated tip for that stratum (VM →",
            f"   `{APPROVED_VM_SHA}`; Fast → `{APPROVED_FAST_SHA}` or a newly",
            "   validated tip). The verification-tool SHA does **not** authorize",
            "   claiming experiments already ran on that tool commit.",
            "5. Do not rewrite original stratum gates; do not invent missing",
            "   runtime evidence.",
            "",
        ]
    )
    path.write_text("\n".join(lines) + "\n")


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--bm-gate", type=Path, default=DEFAULT_BM_GATE)
    parser.add_argument("--vm-gate", type=Path, default=DEFAULT_VM_GATE)
    parser.add_argument("--bm-root", type=Path, default=DEFAULT_BM_ROOT)
    parser.add_argument("--vm-root", type=Path, default=DEFAULT_VM_ROOT)
    parser.add_argument(
        "--live-deploy-root",
        type=Path,
        default=DEFAULT_VM_ROOT.parent,
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    sys.path.insert(0, str(args.repo))
    from benchmark.validation.gate import (
        build_aggregate_campaign_gate_document,
        verify_aggregate_campaign_gate,
    )
    from benchmark.validation.stratum_equivalence import (
        APPROVED_FAST_SHA as EQ_FAST,
        APPROVED_VM_SHA as EQ_VM,
        build_equivalence_document,
        reverify_equivalence_document,
        verify_stratum_code_equivalence,
    )

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    blockers: List[str] = []

    # 1. Preserve original gates byte-for-byte (copy + hash; never mutate sources).
    if not args.bm_gate.exists() or not args.vm_gate.exists():
        print("FAIL: original stratum gate files missing", file=sys.stderr)
        return 2
    bm_bytes = args.bm_gate.read_bytes()
    vm_bytes = args.vm_gate.read_bytes()
    preserved_bm = out_dir / "bare_metal_stratum_gate.original.json"
    preserved_vm = out_dir / "vm_stratum_gate.original.json"
    preserved_bm.write_bytes(bm_bytes)
    preserved_vm.write_bytes(vm_bytes)
    gate_hashes = {
        "bare_metal_stratum_gate.json": hashlib.sha256(bm_bytes).hexdigest(),
        "vm_stratum_gate.json": hashlib.sha256(vm_bytes).hexdigest(),
        "bare_metal_stratum_gate.original.json": _sha256_file(preserved_bm),
        "vm_stratum_gate.original.json": _sha256_file(preserved_vm),
    }
    if gate_hashes["bare_metal_stratum_gate.json"] != gate_hashes[
        "bare_metal_stratum_gate.original.json"
    ]:
        blockers.append("bare_metal_gate_copy_hash_mismatch")
    if gate_hashes["vm_stratum_gate.json"] != gate_hashes[
        "vm_stratum_gate.original.json"
    ]:
        blockers.append("vm_gate_copy_hash_mismatch")

    bm_gate = json.loads(bm_bytes)
    vm_gate = json.loads(vm_bytes)
    if bm_gate.get("git_sha") != APPROVED_FAST_SHA:
        blockers.append("bare_metal_gate_git_sha_unexpected")
    if vm_gate.get("git_sha") != APPROVED_VM_SHA:
        blockers.append("vm_gate_git_sha_unexpected")

    tool_sha = _git_head(args.repo)

    # 2. Git-object equivalence (construction-time independent verification).
    live = verify_stratum_code_equivalence(
        repo=args.repo,
        older_sha=EQ_FAST,
        newer_sha=EQ_VM,
        require_approved_pair=True,
    )
    equivalence = build_equivalence_document(
        live,
        experimentally_validated_fast_sha=EQ_FAST,
        experimentally_validated_vm_sha=EQ_VM,
        verification_tool_git_sha=tool_sha,
        original_gate_hashes={
            "bare_metal_stratum_gate.json": gate_hashes[
                "bare_metal_stratum_gate.json"
            ],
            "vm_stratum_gate.json": gate_hashes["vm_stratum_gate.json"],
        },
    )
    # Independent re-verify of the certificate we are about to store.
    again = reverify_equivalence_document(equivalence, repo=args.repo)
    if not live.ok or not again.ok:
        blockers.extend(f"equivalence:{r}" for r in (live.reasons + again.reasons))

    equiv_path = out_dir / "stratum_code_equivalence.json"
    equiv_path.write_text(json.dumps(equivalence, indent=2) + "\n")

    # 3. Strict non-git acceptance requirements.
    acceptance = _verify_acceptance_reports(bm_root=args.bm_root, vm_root=args.vm_root)
    if not acceptance["ok"]:
        blockers.extend(acceptance["reasons"])

    runtime = _verify_runtime_environment(
        bm_root=args.bm_root,
        vm_root=args.vm_root,
        live_deploy_root=args.live_deploy_root,
    )
    if not runtime["ok"]:
        blockers.extend(runtime["reasons"])

    # Shared frozen contract values from gates.
    for label, doc in (("vm", vm_gate), ("bare_metal", bm_gate)):
        if doc.get("image") != EXPECTED_IMAGE:
            blockers.append(f"{label}_image_mismatch")
        if doc.get("config_sha256") != EXPECTED_CONFIG:
            blockers.append(f"{label}_config_mismatch")
        if doc.get("trace_sha256") != EXPECTED_TRACE:
            blockers.append(f"{label}_trace_mismatch")
        try:
            if float(doc.get("idle_duration_s")) != EXPECTED_IDLE:
                blockers.append(f"{label}_idle_mismatch")
        except (TypeError, ValueError):
            blockers.append(f"{label}_idle_mismatch")
        if not doc.get("gate_pass"):
            blockers.append(f"{label}_gate_not_pass")

    # 4. Aggregate construction (re-verifies equivalence internally).
    aggregate = build_aggregate_campaign_gate_document(
        vm_gate=vm_gate,
        bare_metal_gate=bm_gate,
        git_sha=APPROVED_VM_SHA,
        image=EXPECTED_IMAGE,
        config_digest=EXPECTED_CONFIG,
        trace_sha256=EXPECTED_TRACE,
        idle_duration_s=EXPECTED_IDLE,
        stratum_equivalence=equivalence,
        verification_tool_git_sha=tool_sha,
        repo=args.repo,
    )
    if blockers:
        # Fail closed: never emit aggregate PASS when offline checks failed.
        aggregate["gate_pass"] = False
        aggregate["full_campaign_gate"] = False
        aggregate.setdefault("reasons", [])
        aggregate["reasons"] = sorted(
            set(list(aggregate.get("reasons") or []) + blockers)
        )

    agg_path = out_dir / "aggregate_campaign_gate.json"
    agg_path.write_text(json.dumps(aggregate, indent=2) + "\n")

    # 5. Independent subsequent verification of the written aggregate.
    verify = verify_aggregate_campaign_gate(
        agg_path,
        git_sha=APPROVED_VM_SHA,
        image=EXPECTED_IMAGE,
        config_digest=EXPECTED_CONFIG,
        trace_sha256=EXPECTED_TRACE,
        idle_duration_s=EXPECTED_IDLE,
        repo=args.repo,
    )
    verify_doc = {
        "ok": bool(verify.ok),
        "reasons": list(verify.reasons),
        "gate_path": str(agg_path),
        "verification_tool_git_sha": tool_sha,
    }
    (out_dir / "aggregate_campaign_gate_verify.json").write_text(
        json.dumps(verify_doc, indent=2) + "\n"
    )
    if not verify.ok:
        blockers.extend(f"aggregate_verify:{r}" for r in verify.reasons)

    audit_path = out_dir / "stratum_code_equivalence_audit.md"
    _write_audit_markdown(
        audit_path,
        equivalence=equivalence,
        gate_hashes=gate_hashes,
        acceptance=acceptance,
        runtime=runtime,
        aggregate=aggregate,
        tool_sha=tool_sha,
    )

    summary = {
        "ok": not blockers and bool(aggregate.get("gate_pass")) and bool(verify.ok),
        "blockers": sorted(set(blockers)),
        "gate_file_sha256": gate_hashes,
        "equivalence_ok": bool(live.ok and again.ok),
        "acceptance_ok": bool(acceptance.get("ok")),
        "runtime_ok": bool(runtime.get("ok")),
        "aggregate_gate_pass": bool(aggregate.get("gate_pass")),
        "aggregate_verify_ok": bool(verify.ok),
        "approve_repeats": False,
        "experimentally_validated_fast_sha": APPROVED_FAST_SHA,
        "experimentally_validated_vm_sha": APPROVED_VM_SHA,
        "verification_tool_git_sha": tool_sha,
        "outputs": {
            "stratum_code_equivalence.json": str(equiv_path),
            "stratum_code_equivalence_audit.md": str(audit_path),
            "aggregate_campaign_gate.json": str(agg_path),
            "aggregate_campaign_gate_verify.json": str(
                out_dir / "aggregate_campaign_gate_verify.json"
            ),
        },
        "runtime_evidence": runtime.get("evidence"),
        "acceptance": acceptance,
    }
    (out_dir / "offline_build_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    print(json.dumps(summary, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
