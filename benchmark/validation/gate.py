"""Validation-gate checks before repeated Scenario A experiments."""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence


# Platforms currently runnable in benchmark.run.
REGISTERED_PLATFORMS = (
    "native_pod",
    "substrate",
    "agent_sandbox",
    "opensandbox_batch",
    "opensandbox_fast",
)
# Environment strata: VM vs bare-metal must not be pooled as one homogeneous env.
VM_STRATUM_PLATFORMS = (
    "native_pod",
    "substrate",
    "agent_sandbox",
    "opensandbox_batch",
)
BARE_METAL_STRATUM_PLATFORMS = ("opensandbox_fast",)
STRATUM_PLATFORMS = {
    "vm": VM_STRATUM_PLATFORMS,
    "bare_metal": BARE_METAL_STRATUM_PLATFORMS,
}
# Full five-platform campaign required before authorizing repeated experiments.
FULL_CAMPAIGN_PLATFORMS = (
    "native_pod",
    "substrate",
    "agent_sandbox",
    "opensandbox_batch",
    "opensandbox_fast",
)
FULL_CAMPAIGN_MODES = ("reference", "idle")
DEFAULT_PLATFORMS = REGISTERED_PLATFORMS
DEFAULT_MODES = FULL_CAMPAIGN_MODES
AGGREGATE_GATE_SCHEMA = "scenario_a_aggregate_campaign_gate_v1"
AGGREGATE_GATE_SCHEMA_EQUIVALENCE = "scenario_a_aggregate_campaign_gate_v1_equivalence"
STRATUM_GATE_SCHEMA = "scenario_a_stratum_validation_gate_v1"


@dataclass
class GateCheckResult:
    ok: bool
    reasons: List[str] = field(default_factory=list)
    expected_cells: List[str] = field(default_factory=list)
    observed_cells: List[str] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def config_sha256(path: Path | str) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def git_head_sha(repo: Path | str | None = None) -> str:
    root = Path(repo) if repo is not None else Path.cwd()
    proc = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def resolve_execution_git_sha(
    *,
    repo: Path | str | None = None,
    git_sha_override: str | None = None,
) -> tuple[str, List[str]]:
    """Resolve the execution-source Git SHA without allowing spoofed overrides.

    When the repository has a resolvable HEAD, that SHA is authoritative.
    ``GIT_SHA`` / ``git_sha_override`` may only fill in when HEAD is unavailable
    (e.g. export without ``.git``). An override that disagrees with HEAD is
    rejected — do not use it to bypass stratum execution pins.
    """
    reasons: List[str] = []
    head = git_head_sha(repo)
    override = str(git_sha_override or "").strip()
    if head and override and override != head:
        reasons.append("git_sha_override_spoof_ne_head")
        return head, reasons
    if head:
        return head, reasons
    if override:
        return override, reasons
    reasons.append("execution_git_sha_unresolvable")
    return "", reasons


def expected_execution_sha_for_stratum(
    aggregate_doc: Mapping[str, Any],
    *,
    stratum: str,
) -> str:
    """Return the experimentally validated execution SHA for a repeat stratum."""
    key = str(stratum or "").strip().lower().replace("-", "_")
    if key == "vm":
        return str(
            aggregate_doc.get("experimentally_validated_vm_sha")
            or (aggregate_doc.get("vm_stratum") or {}).get("git_sha")
            or aggregate_doc.get("git_sha")
            or ""
        )
    if key == "bare_metal":
        return str(
            aggregate_doc.get("experimentally_validated_fast_sha")
            or (aggregate_doc.get("bare_metal_stratum") or {}).get("git_sha")
            or ""
        )
    return ""


def missing_campaign_provenance(
    *,
    git_sha: str,
    image: str,
    config_digest: str,
    environment: Mapping[str, Any],
) -> List[str]:
    """Return reasons when campaign provenance required for repeats is incomplete."""
    reasons: List[str] = []
    if not str(git_sha or "").strip():
        reasons.append("git_sha_missing")
    if not str(image or "").strip():
        reasons.append("image_missing")
    elif "sha256:" not in str(image):
        reasons.append("image_digest_missing")
    if not str(config_digest or "").strip():
        reasons.append("config_sha256_missing")
    for key in ("hostname", "kubeconfig"):
        if not str(environment.get(key) or "").strip():
            reasons.append(f"environment_{key}_missing")
    return reasons


def expected_cell_ids(
    platforms: Sequence[str],
    modes: Sequence[str],
    *,
    session: int = 1,
) -> List[str]:
    return [f"{p}_{m}_s{session}" for p in platforms for m in modes]


def is_full_campaign_scope(
    platforms: Sequence[str],
    modes: Sequence[str],
) -> bool:
    return list(platforms) == list(FULL_CAMPAIGN_PLATFORMS) and list(modes) == list(
        FULL_CAMPAIGN_MODES
    )


def build_validation_gate_document(
    *,
    matrix_report: Mapping[str, Any],
    matrix_meta: Mapping[str, Any],
    git_sha: str,
    image: str,
    config_path: str,
    config_digest: str,
    platforms: Sequence[str],
    modes: Sequence[str],
    environment: Mapping[str, Any],
) -> Dict[str, Any]:
    cells = []
    for row in matrix_report.get("runs") or []:
        run_dir = str(row.get("run_dir") or "")
        name = Path(run_dir).name
        cells.append(
            {
                "cell": name,
                "verdict": (row.get("acceptance") or {}).get("verdict"),
                "exit_code": row.get("exit_code"),
                "run_dir": run_dir,
            }
        )
    full_scope = is_full_campaign_scope(platforms, modes)
    return {
        "schema": "scenario_a_validation_gate_v1",
        "gate_pass": bool(matrix_report.get("gate_pass")),
        "full_campaign_gate": full_scope and bool(matrix_report.get("gate_pass")),
        "git_sha": git_sha,
        "image": image,
        "config": config_path,
        "config_sha256": config_digest,
        "platforms": list(platforms),
        "modes": list(modes),
        "expected_cell_count": len(platforms) * len(modes),
        "cells": cells,
        "environment": dict(environment),
        "matrix_campaign": matrix_report.get("campaign"),
        "finished_utc": matrix_report.get("finished_utc"),
        "matrix_meta": {
            "hostname": matrix_meta.get("hostname"),
            "kubeconfig": matrix_meta.get("kubeconfig"),
            "workload_variant": matrix_meta.get("workload_variant"),
        },
    }


def verify_validation_gate(
    gate_path: Path | str,
    *,
    git_sha: str,
    image: str,
    config_path: str,
    config_digest: str,
    platforms: Sequence[str],
    modes: Sequence[str],
    environment: Mapping[str, Any],
    require_session: int = 1,
    require_full_campaign: bool = False,
) -> GateCheckResult:
    """Require a PASS gate matching code, image, config, and environment.

    When ``require_full_campaign`` is True (authorizing the full repeated
    campaign), the gate must cover all five platforms and both modes. A partial
    validation gate (for example Native Pod + Substrate only) may pass its own
    subset checks but must not authorize the full repeated campaign.
    """
    path = Path(gate_path)
    reasons: List[str] = []
    if require_full_campaign:
        platforms = list(FULL_CAMPAIGN_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
    expected = expected_cell_ids(platforms, modes, session=require_session)
    if not path.exists():
        return GateCheckResult(
            ok=False,
            reasons=["validation_gate_report_missing"],
            expected_cells=expected,
        )
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError:
        return GateCheckResult(
            ok=False,
            reasons=["validation_gate_report_invalid_json"],
            expected_cells=expected,
        )

    if not doc.get("gate_pass"):
        reasons.append("validation_gate_not_pass")
    if doc.get("schema") != "scenario_a_validation_gate_v1":
        reasons.append("validation_gate_schema_mismatch")

    # Reject authorizing repeats when either the gate or the current request
    # lacks required provenance (empty git SHA was observed on CP rsync without .git).
    reasons.extend(
        missing_campaign_provenance(
            git_sha=git_sha,
            image=image,
            config_digest=config_digest,
            environment=environment,
        )
    )
    reasons.extend(
        missing_campaign_provenance(
            git_sha=str(doc.get("git_sha") or ""),
            image=str(doc.get("image") or ""),
            config_digest=str(doc.get("config_sha256") or ""),
            environment=doc.get("environment") or {},
        )
    )

    if str(doc.get("git_sha") or "") != str(git_sha):
        reasons.append(
            f"git_sha_mismatch: gate={doc.get('git_sha')!r} current={git_sha!r}"
        )
    if str(doc.get("image") or "") != str(image):
        reasons.append("image_digest_mismatch")
    if str(doc.get("config_sha256") or "") != str(config_digest):
        reasons.append("config_sha256_mismatch")

    gate_platforms = list(doc.get("platforms") or [])
    gate_modes = list(doc.get("modes") or [])
    if require_full_campaign:
        if gate_platforms != list(FULL_CAMPAIGN_PLATFORMS):
            reasons.append(
                "full_campaign_platforms_required:"
                f" gate={gate_platforms} expected={list(FULL_CAMPAIGN_PLATFORMS)}"
            )
        if gate_modes != list(FULL_CAMPAIGN_MODES):
            reasons.append(
                "full_campaign_modes_required:"
                f" gate={gate_modes} expected={list(FULL_CAMPAIGN_MODES)}"
            )
        if not doc.get("full_campaign_gate"):
            reasons.append("full_campaign_gate_flag_not_set")
        if int(doc.get("expected_cell_count") or 0) != len(FULL_CAMPAIGN_PLATFORMS) * len(
            FULL_CAMPAIGN_MODES
        ):
            reasons.append("full_campaign_cell_count_mismatch")
    else:
        if gate_platforms != list(platforms):
            reasons.append("platforms_mismatch")
        if gate_modes != list(modes):
            reasons.append("modes_mismatch")
        if int(doc.get("expected_cell_count") or 0) != len(expected):
            reasons.append("expected_cell_count_mismatch")

    env = doc.get("environment") or {}
    for key in ("hostname", "kubeconfig"):
        if str(env.get(key) or "") != str(environment.get(key) or ""):
            reasons.append(f"environment_{key}_mismatch")

    cells = doc.get("cells") or []
    observed = [str(c.get("cell") or "") for c in cells]
    by_cell = {str(c.get("cell") or ""): c for c in cells}
    for cell_id in expected:
        row = by_cell.get(cell_id)
        if row is None:
            reasons.append(f"missing_cell:{cell_id}")
            continue
        if row.get("verdict") != "PASS":
            reasons.append(f"cell_not_pass:{cell_id}:{row.get('verdict')}")
        if row.get("exit_code") not in (0, None):
            if row.get("exit_code") not in (0,):
                reasons.append(f"cell_nonzero_exit:{cell_id}:{row.get('exit_code')}")

    return GateCheckResult(
        ok=not reasons,
        reasons=reasons,
        expected_cells=expected,
        observed_cells=observed,
        details={
            "gate_path": str(path),
            "gate_git_sha": doc.get("git_sha"),
            "gate_image": doc.get("image"),
            "gate_config_sha256": doc.get("config_sha256"),
            "require_full_campaign": require_full_campaign,
            "gate_platforms": gate_platforms,
            "gate_modes": gate_modes,
        },
    )


def stratum_platforms(stratum: str) -> List[str]:
    key = str(stratum or "").strip().lower().replace("-", "_")
    if key not in STRATUM_PLATFORMS:
        raise ValueError(f"unknown_stratum:{stratum!r}")
    return list(STRATUM_PLATFORMS[key])


def build_stratum_gate_document(
    *,
    stratum: str,
    matrix_report: Mapping[str, Any],
    matrix_meta: Mapping[str, Any],
    git_sha: str,
    image: str,
    config_path: str,
    config_digest: str,
    modes: Sequence[str],
    environment: Mapping[str, Any],
    trace_sha256: str = "",
    idle_duration_s: float | int | None = None,
    platform_runtime: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Build a stratum-scoped validation gate (VM 8-cell or bare-metal 2-cell)."""
    platforms = stratum_platforms(stratum)
    base = build_validation_gate_document(
        matrix_report=matrix_report,
        matrix_meta=matrix_meta,
        git_sha=git_sha,
        image=image,
        config_path=config_path,
        config_digest=config_digest,
        platforms=platforms,
        modes=modes,
        environment=environment,
    )
    expected = expected_cell_ids(platforms, modes)
    observed = [str(c.get("cell") or "") for c in (base.get("cells") or [])]
    # Reject duplicates / unexpected cells in the report.
    unique_ok = len(observed) == len(set(observed))
    complete = set(expected).issubset(set(observed)) and unique_ok
    gate_pass = bool(base.get("gate_pass")) and complete and not (
        set(observed) - set(expected)
    )
    return {
        **base,
        "schema": STRATUM_GATE_SCHEMA,
        "stratum": "bare_metal" if stratum.replace("-", "_").lower() == "bare_metal" else "vm",
        "gate_pass": gate_pass,
        "full_campaign_gate": False,
        "expected_cells": expected,
        "trace_sha256": str(trace_sha256 or ""),
        "idle_duration_s": idle_duration_s,
        "platform_runtime": dict(platform_runtime or {}),
        "stratum_complete": complete,
        "duplicate_cells": sorted({c for c in observed if observed.count(c) > 1}),
    }


def verify_stratum_gate(
    gate_path: Path | str,
    *,
    stratum: str,
    git_sha: str,
    image: str,
    config_path: str,
    config_digest: str,
    modes: Sequence[str],
    environment: Mapping[str, Any],
    trace_sha256: str = "",
    idle_duration_s: float | int | None = None,
    require_session: int = 1,
) -> GateCheckResult:
    """Verify a VM (8-cell) or bare-metal (2-cell) stratum gate."""
    platforms = stratum_platforms(stratum)
    path = Path(gate_path)
    expected = expected_cell_ids(platforms, modes, session=require_session)
    if not path.exists():
        return GateCheckResult(
            ok=False,
            reasons=["stratum_gate_report_missing"],
            expected_cells=expected,
        )
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError:
        return GateCheckResult(
            ok=False,
            reasons=["stratum_gate_report_invalid_json"],
            expected_cells=expected,
        )

    reasons: List[str] = []
    if doc.get("schema") != STRATUM_GATE_SCHEMA:
        reasons.append("stratum_gate_schema_mismatch")
    want_stratum = (
        "bare_metal"
        if str(stratum).replace("-", "_").lower() == "bare_metal"
        else "vm"
    )
    if str(doc.get("stratum") or "") != want_stratum:
        reasons.append(
            f"stratum_mismatch: gate={doc.get('stratum')!r} expected={want_stratum!r}"
        )
    if not doc.get("gate_pass"):
        reasons.append("stratum_gate_not_pass")

    # Reuse provenance / cell PASS checks via the base verifier semantics.
    base = verify_validation_gate(
        path,
        git_sha=git_sha,
        image=image,
        config_path=config_path,
        config_digest=config_digest,
        platforms=platforms,
        modes=modes,
        environment=environment,
        require_session=require_session,
        require_full_campaign=False,
    )
    # Base schema check expects v1; strip that reason and keep the rest.
    for reason in base.reasons:
        if reason == "validation_gate_schema_mismatch":
            continue
        reasons.append(reason)

    if list(doc.get("platforms") or []) != platforms:
        reasons.append(
            f"stratum_platforms_mismatch: gate={doc.get('platforms')} expected={platforms}"
        )
    if int(doc.get("expected_cell_count") or 0) != len(expected):
        reasons.append("stratum_expected_cell_count_mismatch")

    observed = [str(c.get("cell") or "") for c in (doc.get("cells") or [])]
    if len(observed) != len(set(observed)):
        reasons.append("stratum_duplicate_cells")
    extras = sorted(set(observed) - set(expected))
    if extras:
        reasons.append(f"stratum_unexpected_cells:{extras}")

    if trace_sha256 and str(doc.get("trace_sha256") or "") != str(trace_sha256):
        reasons.append("trace_sha256_mismatch")
    if idle_duration_s is not None and doc.get("idle_duration_s") not in (
        idle_duration_s,
        float(idle_duration_s),
    ):
        # Allow int/float equality.
        try:
            if float(doc.get("idle_duration_s")) != float(idle_duration_s):
                reasons.append("idle_duration_mismatch")
        except (TypeError, ValueError):
            reasons.append("idle_duration_mismatch")

    env = doc.get("environment") or {}
    for key in ("hostname", "kubeconfig", "stratum_host_class"):
        # stratum_host_class is required on stratum gates for provenance.
        if key == "stratum_host_class":
            if not str(env.get(key) or environment.get(key) or "").strip():
                reasons.append("environment_stratum_host_class_missing")
            elif str(env.get(key) or "") != str(environment.get(key) or env.get(key) or ""):
                if str(environment.get(key) or ""):
                    if str(env.get(key) or "") != str(environment.get(key) or ""):
                        reasons.append("environment_stratum_host_class_mismatch")
            continue

    return GateCheckResult(
        ok=not reasons,
        reasons=sorted(set(reasons)),
        expected_cells=expected,
        observed_cells=observed,
        details={
            "gate_path": str(path),
            "stratum": want_stratum,
            "gate_git_sha": doc.get("git_sha"),
            "gate_image": doc.get("image"),
            "gate_config_sha256": doc.get("config_sha256"),
        },
    )


def _stratum_cell_reasons(
    doc: Mapping[str, Any],
    *,
    label: str,
    platforms: Sequence[str],
    modes: Sequence[str] = FULL_CAMPAIGN_MODES,
) -> List[str]:
    """Validate exact cells, modes, exit codes, and durable artifact pointers."""
    reasons: List[str] = []
    gate_modes = list(doc.get("modes") or [])
    if gate_modes != list(modes):
        reasons.append(f"{label}_modes_mismatch:{gate_modes}")
    expected = expected_cell_ids(platforms, modes)
    documented = list(doc.get("expected_cells") or [])
    if documented and documented != expected:
        reasons.append(f"{label}_expected_cells_mismatch")
    if int(doc.get("expected_cell_count") or 0) != len(expected):
        reasons.append(f"{label}_expected_cell_count_mismatch")
    cells = list(doc.get("cells") or [])
    observed = [str(c.get("cell") or "") for c in cells]
    if len(observed) != len(set(observed)):
        reasons.append(f"{label}_duplicate_cells")
    extras = sorted(set(observed) - set(expected))
    if extras:
        reasons.append(f"{label}_unexpected_cells:{extras}")
    by_cell = {str(c.get("cell") or ""): c for c in cells}
    for cell_id in expected:
        row = by_cell.get(cell_id)
        if row is None:
            reasons.append(f"{label}_missing_cell:{cell_id}")
            continue
        if row.get("verdict") != "PASS":
            reasons.append(f"{label}_cell_not_pass:{cell_id}:{row.get('verdict')}")
        if row.get("exit_code") not in (0,):
            reasons.append(f"{label}_cell_nonzero_exit:{cell_id}:{row.get('exit_code')}")
        run_dir = str(row.get("run_dir") or "").strip()
        if not run_dir:
            reasons.append(f"{label}_cell_missing_run_dir:{cell_id}")
    env = doc.get("environment") or {}
    for key in ("hostname", "kubeconfig", "stratum_host_class"):
        if not str(env.get(key) or "").strip():
            reasons.append(f"{label}_environment_{key}_missing")
    want_class = "bare_metal" if label == "bare_metal" else "vm"
    if str(env.get("stratum_host_class") or "") and str(
        env.get("stratum_host_class") or ""
    ) != want_class:
        reasons.append(
            f"{label}_environment_stratum_host_class_mismatch:"
            f"{env.get('stratum_host_class')!r}"
        )
    # Durable primary artifact evidence when the stratum gate records it.
    preserve = doc.get("preserve") or doc.get("durable_artifacts") or {}
    if isinstance(preserve, Mapping) and preserve:
        if preserve.get("verified") is False:
            reasons.append(f"{label}_durable_artifacts_not_verified")
        for key in ("matrix_report", "validation_gate", "preserve_dir"):
            if key in preserve and not str(preserve.get(key) or "").strip():
                reasons.append(f"{label}_durable_artifact_{key}_missing")
    return reasons


def platforms_match_authorized_stratum(
    platforms: Sequence[str],
    *,
    stratum: str,
) -> bool:
    """True iff the platform set exactly matches an authorized environment stratum."""
    key = str(stratum or "").strip().lower().replace("-", "_")
    return list(platforms) == list(STRATUM_PLATFORMS.get(key) or ())


def build_aggregate_campaign_gate_document(
    *,
    vm_gate: Mapping[str, Any],
    bare_metal_gate: Mapping[str, Any],
    git_sha: str,
    image: str,
    config_digest: str,
    trace_sha256: str,
    idle_duration_s: float | int,
    stratum_equivalence: Mapping[str, Any] | None = None,
    verification_tool_git_sha: str | None = None,
    repo: Path | str | None = None,
) -> Dict[str, Any]:
    """Aggregate gate requiring both complete stratum gates with matching provenance.

    Exact-SHA policy (default): both stratum gates must record ``git_sha`` equal to
    the aggregate ``git_sha`` argument, and cross-stratum ``git_sha`` must match.

    Equivalence-aware policy: when ``stratum_equivalence`` is provided, Git-object
    equivalence is re-verified independently (never trusting a stored ok flag).
    Experimentally validated VM/Fast SHAs may then differ, while image/config/trace
    /idle remain strictly identical. The aggregate document distinguishes
    experimentally validated SHAs from ``verification_tool_git_sha``.
    """
    from benchmark.validation.stratum_equivalence import (
        EQUIVALENCE_POLICY_VERSION,
        reverify_equivalence_document,
    )

    reasons: List[str] = []
    equivalence_mode = stratum_equivalence is not None
    schema = (
        AGGREGATE_GATE_SCHEMA_EQUIVALENCE
        if equivalence_mode
        else AGGREGATE_GATE_SCHEMA
    )

    for label, doc in (("vm", vm_gate), ("bare_metal", bare_metal_gate)):
        if doc.get("schema") != STRATUM_GATE_SCHEMA:
            reasons.append(f"{label}_schema_mismatch")
        if not doc.get("gate_pass"):
            reasons.append(f"{label}_gate_not_pass")
        if str(doc.get("image") or "") != str(image):
            reasons.append(f"{label}_image_mismatch")
        if str(doc.get("config_sha256") or "") != str(config_digest):
            reasons.append(f"{label}_config_sha256_mismatch")
        if str(doc.get("trace_sha256") or "") != str(trace_sha256):
            reasons.append(f"{label}_trace_sha256_mismatch")
        try:
            if float(doc.get("idle_duration_s")) != float(idle_duration_s):
                reasons.append(f"{label}_idle_duration_mismatch")
        except (TypeError, ValueError):
            reasons.append(f"{label}_idle_duration_mismatch")

    if str(vm_gate.get("stratum") or "") != "vm":
        reasons.append("vm_stratum_field_mismatch")
    if str(bare_metal_gate.get("stratum") or "") != "bare_metal":
        reasons.append("bare_metal_stratum_field_mismatch")
    if list(vm_gate.get("platforms") or []) != list(VM_STRATUM_PLATFORMS):
        reasons.append("vm_platforms_incomplete")
    if list(bare_metal_gate.get("platforms") or []) != list(BARE_METAL_STRATUM_PLATFORMS):
        reasons.append("bare_metal_platforms_incomplete")

    # Shared frozen contract must match across strata (except git_sha under
    # verified equivalence).
    for key in ("image", "config_sha256", "trace_sha256"):
        if str(vm_gate.get(key) or "") != str(bare_metal_gate.get(key) or ""):
            reasons.append(f"cross_stratum_{key}_mismatch")

    equivalence_block: Dict[str, Any] | None = None
    experimentally_validated_vm_sha = str(vm_gate.get("git_sha") or "")
    experimentally_validated_fast_sha = str(bare_metal_gate.get("git_sha") or "")
    tool_sha = str(verification_tool_git_sha or git_sha or "").strip()

    if equivalence_mode:
        assert stratum_equivalence is not None
        root = Path(repo) if repo is not None else Path.cwd()
        # Independently re-verify from Git objects; ignore stored ok alone.
        live = reverify_equivalence_document(stratum_equivalence, repo=root)
        if not live.ok:
            reasons.extend(f"equivalence:{r}" for r in live.reasons)
        # Gate SHAs must match the experimentally validated pair in the cert.
        cert_fast = str(
            stratum_equivalence.get("experimentally_validated_fast_sha") or ""
        )
        cert_vm = str(
            stratum_equivalence.get("experimentally_validated_vm_sha") or ""
        )
        if experimentally_validated_fast_sha != cert_fast:
            reasons.append("bare_metal_git_sha_ne_equivalence_fast_sha")
        if experimentally_validated_vm_sha != cert_vm:
            reasons.append("vm_git_sha_ne_equivalence_vm_sha")
        # Aggregate git_sha under equivalence mode is the VM experimental tip
        # (campaign content tip); Fast tip is retained via equivalence.
        if str(git_sha) != experimentally_validated_vm_sha:
            reasons.append("aggregate_git_sha_ne_vm_experimental_sha")
        if str(vm_gate.get("git_sha") or "") != str(git_sha):
            # VM must still match the aggregate campaign tip.
            reasons.append("vm_git_sha_mismatch")
        # Cross-stratum git_sha mismatch is expected and allowed only when
        # live equivalence verification passed.
        if experimentally_validated_vm_sha != experimentally_validated_fast_sha:
            if live.ok:
                pass
            else:
                reasons.append("cross_stratum_git_sha_mismatch")
        equivalence_block = {
            "policy_version": EQUIVALENCE_POLICY_VERSION,
            "live_ok": bool(live.ok),
            "live_reasons": list(live.reasons),
            "certificate": dict(stratum_equivalence),
            "experimentally_validated_vm_sha": experimentally_validated_vm_sha,
            "experimentally_validated_fast_sha": experimentally_validated_fast_sha,
            "verification_tool_git_sha": tool_sha,
            "note": (
                "Experiments ran on experimentally_validated_* SHAs. "
                "verification_tool_git_sha identifies the offline tool commit "
                "that built/verified this aggregate; it is not an experimental "
                "execution SHA."
            ),
        }
    else:
        # Strict exact-SHA policy (unchanged).
        for label, doc in (("vm", vm_gate), ("bare_metal", bare_metal_gate)):
            if str(doc.get("git_sha") or "") != str(git_sha):
                reasons.append(f"{label}_git_sha_mismatch")
        if str(vm_gate.get("git_sha") or "") != str(
            bare_metal_gate.get("git_sha") or ""
        ):
            reasons.append("cross_stratum_git_sha_mismatch")

    reasons.extend(
        _stratum_cell_reasons(
            vm_gate, label="vm", platforms=VM_STRATUM_PLATFORMS
        )
    )
    reasons.extend(
        _stratum_cell_reasons(
            bare_metal_gate,
            label="bare_metal",
            platforms=BARE_METAL_STRATUM_PLATFORMS,
        )
    )

    vm_expected = expected_cell_ids(VM_STRATUM_PLATFORMS, FULL_CAMPAIGN_MODES)
    bm_expected = expected_cell_ids(BARE_METAL_STRATUM_PLATFORMS, FULL_CAMPAIGN_MODES)
    out: Dict[str, Any] = {
        "schema": schema,
        "gate_pass": not reasons,
        "full_campaign_gate": not reasons,
        "git_sha": git_sha,
        "image": image,
        "config_sha256": config_digest,
        "trace_sha256": trace_sha256,
        "idle_duration_s": idle_duration_s,
        "modes": list(FULL_CAMPAIGN_MODES),
        "authorized_strata": {
            "vm": list(VM_STRATUM_PLATFORMS),
            "bare_metal": list(BARE_METAL_STRATUM_PLATFORMS),
        },
        "expected_cells": vm_expected + bm_expected,
        "vm_stratum": {
            "gate_pass": bool(vm_gate.get("gate_pass")),
            "git_sha": experimentally_validated_vm_sha,
            "platforms": list(vm_gate.get("platforms") or []),
            "modes": list(vm_gate.get("modes") or []),
            "expected_cell_count": vm_gate.get("expected_cell_count"),
            "expected_cells": vm_expected,
            "cells": list(vm_gate.get("cells") or []),
            "environment": dict(vm_gate.get("environment") or {}),
            "preserve": dict(
                (vm_gate.get("preserve") or vm_gate.get("durable_artifacts") or {})
            ),
        },
        "bare_metal_stratum": {
            "gate_pass": bool(bare_metal_gate.get("gate_pass")),
            "git_sha": experimentally_validated_fast_sha,
            "platforms": list(bare_metal_gate.get("platforms") or []),
            "modes": list(bare_metal_gate.get("modes") or []),
            "expected_cell_count": bare_metal_gate.get("expected_cell_count"),
            "expected_cells": bm_expected,
            "cells": list(bare_metal_gate.get("cells") or []),
            "environment": dict(bare_metal_gate.get("environment") or {}),
            "preserve": dict(
                (
                    bare_metal_gate.get("preserve")
                    or bare_metal_gate.get("durable_artifacts")
                    or {}
                )
            ),
        },
        "reasons": reasons,
        "approve_repeats": False,
    }
    if equivalence_block is not None:
        out["stratum_code_equivalence"] = equivalence_block
        out["experimentally_validated_vm_sha"] = experimentally_validated_vm_sha
        out["experimentally_validated_fast_sha"] = experimentally_validated_fast_sha
        out["verification_tool_git_sha"] = tool_sha
        out["provenance_policy"] = "stratum_specific_code_equivalence_v1"
    else:
        out["provenance_policy"] = "exact_git_sha_v1"
    return out


def verify_aggregate_campaign_gate(
    gate_path: Path | str,
    *,
    git_sha: str,
    image: str,
    config_digest: str,
    trace_sha256: str,
    idle_duration_s: float | int,
    repeat_platforms: Sequence[str] | None = None,
    repeat_stratum: str | None = None,
    repo: Path | str | None = None,
    original_gate_paths: Mapping[str, Path | str] | None = None,
) -> GateCheckResult:
    """Authorize five-platform repeats only when both strata PASS with matching contract.

    Supports exact-SHA aggregates (``scenario_a_aggregate_campaign_gate_v1``) and
    equivalence-aware aggregates
    (``scenario_a_aggregate_campaign_gate_v1_equivalence``). Equivalence mode
    always re-runs Git-object verification; a stored ``ok=true`` flag is never
    sufficient.

    ``git_sha`` is the **execution-source** SHA of the checkout that will run
    cells — never the offline verification-tool revision. In equivalence mode
    with ``repeat_stratum``:

    - ``vm`` → must equal ``experimentally_validated_vm_sha``
    - ``bare_metal`` → must equal ``experimentally_validated_fast_sha``

    When ``repeat_platforms`` / ``repeat_stratum`` are provided, also require that
    the requested repeated run matches an authorized environment stratum exactly
    (VM eight-cell set or bare-metal Fast-only set). Mixing strata is rejected.
    """
    from benchmark.validation.stratum_equivalence import (
        reverify_equivalence_document,
    )

    path = Path(gate_path)
    expected = expected_cell_ids(FULL_CAMPAIGN_PLATFORMS, FULL_CAMPAIGN_MODES)
    if not path.exists():
        return GateCheckResult(
            ok=False,
            reasons=["aggregate_gate_report_missing"],
            expected_cells=expected,
        )
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError:
        return GateCheckResult(
            ok=False,
            reasons=["aggregate_gate_report_invalid_json"],
            expected_cells=expected,
        )
    reasons: List[str] = []
    schema = str(doc.get("schema") or "")
    equivalence_mode = schema == AGGREGATE_GATE_SCHEMA_EQUIVALENCE
    if schema not in (AGGREGATE_GATE_SCHEMA, AGGREGATE_GATE_SCHEMA_EQUIVALENCE):
        reasons.append("aggregate_gate_schema_mismatch")
    if not doc.get("gate_pass"):
        reasons.append("aggregate_gate_not_pass")
    if not doc.get("full_campaign_gate"):
        reasons.append("full_campaign_gate_flag_not_set")
    if doc.get("approve_repeats") is True:
        reasons.append("approve_repeats_must_remain_false")
    reasons.extend(
        missing_campaign_provenance(
            git_sha=git_sha,
            image=image,
            config_digest=config_digest,
            environment={"hostname": "aggregate", "kubeconfig": "aggregate"},
        )
    )
    # Drop hostname/kubeconfig aggregate placeholders from provenance helper.
    reasons = [
        r
        for r in reasons
        if r not in {"environment_hostname_missing", "environment_kubeconfig_missing"}
    ]

    stratum_for_exec = (repeat_stratum or "").strip().lower().replace("-", "_")
    if equivalence_mode and stratum_for_exec in ("vm", "bare_metal"):
        want_exec = expected_execution_sha_for_stratum(
            doc, stratum=stratum_for_exec
        )
        if not want_exec:
            reasons.append("stratum_experimental_execution_sha_missing")
        elif str(git_sha) != want_exec:
            reasons.append(
                f"execution_sha_ne_stratum_experimental_sha:"
                f"stratum={stratum_for_exec}:got={git_sha}:want={want_exec}"
            )
        tool = str(doc.get("verification_tool_git_sha") or "")
        if tool and str(git_sha) == tool and tool != want_exec:
            reasons.append("execution_sha_is_verification_tool_not_experimental")
    else:
        # Exact-SHA policy, or equivalence document check without a repeat stratum:
        # caller SHA must match the aggregate tip (VM experimental under equivalence).
        if str(doc.get("git_sha") or "") != str(git_sha):
            reasons.append("git_sha_mismatch")

    if str(doc.get("image") or "") != str(image):
        reasons.append("image_digest_mismatch")
    if str(doc.get("config_sha256") or "") != str(config_digest):
        reasons.append("config_sha256_mismatch")
    if str(doc.get("trace_sha256") or "") != str(trace_sha256):
        reasons.append("trace_sha256_mismatch")
    try:
        if float(doc.get("idle_duration_s")) != float(idle_duration_s):
            reasons.append("idle_duration_mismatch")
    except (TypeError, ValueError):
        reasons.append("idle_duration_mismatch")
    if list(doc.get("modes") or []) and list(doc.get("modes") or []) != list(
        FULL_CAMPAIGN_MODES
    ):
        reasons.append("aggregate_modes_mismatch")
    for r in doc.get("reasons") or []:
        reasons.append(f"embedded:{r}")

    if equivalence_mode:
        block = doc.get("stratum_code_equivalence") or {}
        cert = block.get("certificate") or {}
        if not cert:
            reasons.append("equivalence_certificate_missing")
        else:
            root = Path(repo) if repo is not None else Path.cwd()
            live = reverify_equivalence_document(
                cert,
                repo=root,
                original_gate_paths=original_gate_paths,
            )
            if not live.ok:
                reasons.extend(f"equivalence_reverify:{r}" for r in live.reasons)
            # Do not trust stored live_ok / certificate.ok without reverify.
            if block.get("live_ok") is True and not live.ok:
                reasons.append("stored_live_ok_true_but_reverify_failed")
            # Launch-path audits must bind gate hashes; fail closed if omitted.
            if original_gate_paths is None and (
                repeat_stratum is not None or repeat_platforms is not None
            ):
                reasons.append("original_gate_paths_required_for_repeat_authorization")
        # Distinguish experimental SHAs from verification-tool SHA.
        if not str(doc.get("experimentally_validated_vm_sha") or "").strip():
            reasons.append("experimentally_validated_vm_sha_missing")
        if not str(doc.get("experimentally_validated_fast_sha") or "").strip():
            reasons.append("experimentally_validated_fast_sha_missing")
        if not str(doc.get("verification_tool_git_sha") or "").strip():
            reasons.append("verification_tool_git_sha_missing")
        if str(doc.get("experimentally_validated_vm_sha") or "") != str(
            (doc.get("vm_stratum") or {}).get("git_sha") or ""
        ):
            reasons.append("vm_experimental_sha_ne_embedded_vm_stratum_git_sha")
        if str(doc.get("experimentally_validated_fast_sha") or "") != str(
            (doc.get("bare_metal_stratum") or {}).get("git_sha") or ""
        ):
            reasons.append(
                "fast_experimental_sha_ne_embedded_bare_metal_stratum_git_sha"
            )
        if str(doc.get("git_sha") or "") != str(
            doc.get("experimentally_validated_vm_sha") or ""
        ):
            reasons.append("aggregate_git_sha_ne_vm_experimental_sha")
    else:
        # Exact-SHA aggregates must not smuggle an equivalence block.
        if doc.get("stratum_code_equivalence"):
            reasons.append("exact_sha_aggregate_has_equivalence_block")

    # Re-validate underlying stratum summaries embedded in the aggregate doc.
    for label, platforms in (
        ("vm_stratum", VM_STRATUM_PLATFORMS),
        ("bare_metal_stratum", BARE_METAL_STRATUM_PLATFORMS),
    ):
        block = doc.get(label) or {}
        if not block.get("gate_pass"):
            reasons.append(f"{label}_not_pass")
        # Reconstruct a minimal stratum-shaped doc for cell/env checks.
        reconstructed = {
            "modes": block.get("modes") or list(FULL_CAMPAIGN_MODES),
            "expected_cells": block.get("expected_cells")
            or expected_cell_ids(platforms, FULL_CAMPAIGN_MODES),
            "expected_cell_count": block.get("expected_cell_count")
            or len(platforms) * len(FULL_CAMPAIGN_MODES),
            "cells": block.get("cells") or [],
            "environment": block.get("environment") or {},
            "preserve": block.get("preserve") or {},
        }
        short = "vm" if label.startswith("vm") else "bare_metal"
        reasons.extend(
            _stratum_cell_reasons(
                reconstructed, label=short, platforms=platforms
            )
        )

    # Repeated runs must target exactly one authorized stratum.
    if repeat_stratum is not None or repeat_platforms is not None:
        stratum = (repeat_stratum or "").strip().lower().replace("-", "_")
        plats = list(repeat_platforms or [])
        authorized = doc.get("authorized_strata") or {
            "vm": list(VM_STRATUM_PLATFORMS),
            "bare_metal": list(BARE_METAL_STRATUM_PLATFORMS),
        }
        if stratum and stratum not in ("vm", "bare_metal"):
            reasons.append(f"repeat_unknown_stratum:{stratum}")
        elif stratum:
            auth_plats = list(authorized.get(stratum) or [])
            if plats and list(plats) != auth_plats:
                reasons.append(
                    f"repeat_stratum_platform_mismatch:stratum={stratum}"
                )
            elif not plats and not platforms_match_authorized_stratum(
                auth_plats, stratum=stratum
            ):
                reasons.append(f"repeat_stratum_unauthorized:{stratum}")
        elif plats:
            matched = [
                name
                for name, auth in authorized.items()
                if list(plats) == list(auth)
            ]
            if len(matched) != 1:
                reasons.append(
                    "repeat_platforms_not_exact_authorized_stratum:"
                    f"{plats}"
                )

    return GateCheckResult(
        ok=not reasons,
        reasons=sorted(set(reasons)),
        expected_cells=expected,
        observed_cells=list(doc.get("expected_cells") or []),
        details={
            "gate_path": str(path),
            "schema": doc.get("schema"),
            "execution_git_sha": git_sha,
            "repeat_stratum": stratum_for_exec or None,
        },
    )
