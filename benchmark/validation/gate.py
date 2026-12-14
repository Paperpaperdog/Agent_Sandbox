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
