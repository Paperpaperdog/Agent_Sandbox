"""Git-object stratum code-equivalence verification (Scenario A).

Policy version ``scenario_a_stratum_code_equivalence_v1`` allows retaining a
bare-metal Fast gate recorded at commit A when the VM gate was recorded at
descendant commit B **only if** Git objects prove that every shared / Fast
execution surface is byte-identical and the sole runtime delta is the approved
Substrate WorkerPool ``template.nodeSelector`` schema correction.

This module never trusts a stored ``equivalence=true`` flag. Callers must
re-run verification against a local Git repository that contains both objects.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence


EQUIVALENCE_POLICY_VERSION = "scenario_a_stratum_code_equivalence_v1"
EQUIVALENCE_SCHEMA = "scenario_a_stratum_code_equivalence_v1"

# Experimentally validated pair approved by Natalia (2026-12-15).
APPROVED_FAST_SHA = "55a10e0cddec365694a1b29a03ebe07370225184"
APPROVED_VM_SHA = "44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8"

# Sole allowed *runtime* source delta between the approved pair.
ALLOWED_RUNTIME_DELTA_PATHS = frozenset({"benchmark/adapters/substrate.py"})

# Allowed non-runtime deltas (tests / docs).
ALLOWED_TEST_DELTA_PATHS = frozenset({"benchmark/tests/test_workload_launch.py"})
ALLOWED_DOCS_PREFIXES = ("research/",)

# Paths that must remain byte-identical (shared / Fast / other VM adapters).
REQUIRED_IDENTICAL_PATHS: tuple[str, ...] = (
    "benchmark/adapters/opensandbox_fast.py",
    "benchmark/adapters/opensandbox_base.py",
    "benchmark/adapters/opensandbox_batch.py",
    "benchmark/adapters/native_pod.py",
    "benchmark/adapters/agent_sandbox.py",
    "benchmark/adapters/placement.py",
    "benchmark/adapters/workload_launch.py",
    "benchmark/adapters/base.py",
    "benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml",
    "benchmark/configs/scenario_a_ghcr_status_api.yaml",
    "benchmark/requirements.txt",
    "benchmark/run.py",
    "benchmark/runtime_env.py",
    "benchmark/scripts/run_controlled_matrix.sh",
    "benchmark/scenarios/scenario_a.py",
    "benchmark/metrics/resources.py",
    "benchmark/validation/acceptance.py",
    "benchmark/validation/gate.py",
    "benchmark/verifiers/django_11099.py",
    "benchmark/verifiers/assertion_manifest.yaml",
    "benchmark/tests/test_opensandbox_fast.py",
    "benchmark/tests/test_scenario_a_orchestration.py",
    "benchmark/tests/test_scenario_a_shared_config_freeze.py",
)


@dataclass
class EquivalenceResult:
    ok: bool
    reasons: List[str] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _git(
    repo: Path,
    *args: str,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def resolve_commit(repo: Path, rev: str) -> str:
    """Resolve ``rev`` to a full 40-char commit ID; empty string if missing."""
    proc = _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}")
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def object_exists(repo: Path, oid: str) -> bool:
    proc = _git(repo, "cat-file", "-e", oid)
    return proc.returncode == 0


def blob_sha256(repo: Path, rev: str, path: str) -> str | None:
    proc = _git(repo, "show", f"{rev}:{path}")
    if proc.returncode != 0:
        return None
    return hashlib.sha256((proc.stdout or "").encode()).hexdigest()


def git_blob_oid(repo: Path, rev: str, path: str) -> str | None:
    """Return the Git blob object ID for ``path`` at ``rev``, or None."""
    proc = _git(repo, "ls-tree", rev, "--", path)
    if proc.returncode != 0:
        return None
    line = (proc.stdout or "").strip().splitlines()
    if not line:
        return None
    # <mode> <type> <oid>\t<path>
    parts = line[0].split()
    if len(parts) < 3:
        return None
    if parts[1] != "blob":
        return None
    return parts[2]


def is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    proc = _git(repo, "merge-base", "--is-ancestor", ancestor, descendant)
    return proc.returncode == 0


def _path_allowed(path: str) -> str | None:
    """Return allow class or None if path is forbidden."""
    if path in ALLOWED_RUNTIME_DELTA_PATHS:
        return "runtime"
    if path in ALLOWED_TEST_DELTA_PATHS:
        return "test"
    if any(path.startswith(prefix) for prefix in ALLOWED_DOCS_PREFIXES):
        return "docs"
    return None


def _classify_diff_entry(status: str, path: str, new_path: str | None = None) -> List[str]:
    """Return reasons for a single name-status entry."""
    reasons: List[str] = []
    st = (status or "").strip()
    # Renames / copies are never permitted under this policy.
    if st.startswith("R") or st.startswith("C"):
        reasons.append(f"unexpected_rename_or_copy:{st}:{path}->{new_path or ''}")
        return reasons
    if st.startswith("A"):
        if _path_allowed(path) is None:
            reasons.append(f"unexpected_addition:{path}")
        return reasons
    if st.startswith("D"):
        reasons.append(f"unexpected_deletion:{path}")
        return reasons
    if st.startswith("T"):
        reasons.append(f"unexpected_type_change:{path}")
        return reasons
    if st.startswith("M") or st == "M":
        if _path_allowed(path) is None:
            reasons.append(f"unexpected_modification:{path}")
        return reasons
    reasons.append(f"unexpected_diff_status:{st}:{path}")
    return reasons


def _diff_name_status(repo: Path, older: str, newer: str) -> List[tuple[str, str, str | None]]:
    """Return list of (status, path, new_path_or_None)."""
    proc = _git(repo, "diff", "--name-status", "-M", older, newer)
    if proc.returncode != 0:
        raise RuntimeError(f"git_diff_name_status_failed:{proc.stderr.strip()}")
    entries: List[tuple[str, str, str | None]] = []
    for line in (proc.stdout or "").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        if status.startswith(("R", "C")) and len(parts) >= 3:
            entries.append((status, parts[1], parts[2]))
        elif len(parts) >= 2:
            entries.append((status, parts[1], None))
        else:
            entries.append((status, "", None))
    return entries


def _diff_raw_mode_changes(repo: Path, older: str, newer: str) -> List[str]:
    """Detect mode-only or unexpected mode changes via ``git diff --raw``."""
    proc = _git(repo, "diff", "--raw", "-M", older, newer)
    if proc.returncode != 0:
        return [f"git_diff_raw_failed:{proc.stderr.strip()}"]
    reasons: List[str] = []
    for line in (proc.stdout or "").splitlines():
        # :oldmode newmode oldsha newsha status\tpath
        if not line.startswith(":"):
            continue
        meta, _, path_part = line.partition("\t")
        fields = meta[1:].split()
        if len(fields) < 5:
            continue
        old_mode, new_mode = fields[0], fields[1]
        status = fields[4]
        path = path_part.split("\t")[0]
        if old_mode != new_mode:
            reasons.append(f"unexpected_mode_change:{path}:{old_mode}->{new_mode}")
        if status.startswith(("R", "C")):
            reasons.append(f"unexpected_raw_rename:{status}:{path}")
    return reasons


def _substrate_runtime_delta_ok(repo: Path, older: str, newer: str) -> List[str]:
    """Semantic checks that substrate.py delta is only WorkerPool nodeSelector fix."""
    reasons: List[str] = []
    older_src_proc = _git(repo, "show", f"{older}:benchmark/adapters/substrate.py")
    newer_src_proc = _git(repo, "show", f"{newer}:benchmark/adapters/substrate.py")
    if older_src_proc.returncode != 0 or newer_src_proc.returncode != 0:
        return ["substrate_blob_unavailable"]
    older_src = older_src_proc.stdout or ""
    newer_src = newer_src_proc.stdout or ""

    # Older tip nested scheduling under template.spec (the rejected PodSpec shape).
    if '"spec": worker_pod_spec' not in older_src and "'spec': worker_pod_spec" not in older_src:
        # Also accept dict literal form with nested spec key after resources.
        if re.search(r'"template"\s*:\s*\{[^}]*"spec"\s*:\s*worker_pod_spec', older_src, re.S) is None:
            if "worker_pod_spec" not in older_src:
                reasons.append("substrate_older_missing_template_spec_nest")
    # Newer tip must not nest template.spec for WorkerPool.
    if "worker_pod_spec" in newer_src:
        reasons.append("substrate_newer_still_has_worker_pod_spec")
    if re.search(
        r'"template"\s*:\s*\{[^}]*"spec"\s*:\s*worker_pod_spec',
        newer_src,
        re.S,
    ):
        reasons.append("substrate_newer_nests_template_spec")

    # Newer must apply nodeSelector onto template (CRD field).
    if "apply_node_selector(template" not in newer_src:
        reasons.append("substrate_newer_missing_apply_node_selector_on_template")
    if "apply_node_selector(worker_pod_spec" in newer_src:
        reasons.append("substrate_newer_applies_selector_to_pod_spec")

    # Diff hunks must stay inside _ensure_pool_and_template.
    diff = _git(repo, "diff", "-U0", older, newer, "--", "benchmark/adapters/substrate.py")
    if diff.returncode != 0:
        return reasons + [f"substrate_diff_failed:{diff.stderr.strip()}"]
    hunk_re = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")
    # Locate function line numbers in newer source.
    fn_match = re.search(r"^    def _ensure_pool_and_template\(", newer_src, re.M)
    if not fn_match:
        reasons.append("substrate_newer_missing_ensure_pool_and_template")
        return reasons
    fn_start = newer_src[: fn_match.start()].count("\n") + 1
    # Next method at same indent ends the function.
    rest = newer_src[fn_match.end() :]
    next_fn = re.search(r"\n    def ", rest)
    if next_fn:
        fn_end = fn_start + rest[: next_fn.start()].count("\n")
    else:
        fn_end = newer_src.count("\n") + 1
    for line in (diff.stdout or "").splitlines():
        m = hunk_re.match(line)
        if not m:
            continue
        new_start = int(m.group(3))
        new_count = int(m.group(4) or "1")
        new_end = new_start if new_count == 0 else new_start + new_count - 1
        if new_count > 0 and (new_start < fn_start or new_end > fn_end):
            reasons.append(
                f"substrate_diff_outside_ensure_pool_and_template:"
                f"hunk=+{new_start},{new_count}_fn={fn_start}-{fn_end}"
            )
    return reasons


def _test_delta_ok(repo: Path, newer: str) -> List[str]:
    """Regression test file may only add WorkerPool structure coverage."""
    reasons: List[str] = []
    proc = _git(repo, "show", f"{newer}:benchmark/tests/test_workload_launch.py")
    if proc.returncode != 0:
        return ["test_workload_launch_blob_unavailable"]
    text = proc.stdout or ""
    if "test_workerpool_manifest_pins_node_selector_on_template" not in text:
        reasons.append("missing_workerpool_node_selector_regression_test")
    if 'self.assertNotIn("spec", template)' not in text and "assertNotIn('spec', template)" not in text:
        reasons.append("regression_test_missing_no_template_spec_assertion")
    return reasons


def verify_stratum_code_equivalence(
    *,
    repo: Path | str,
    older_sha: str,
    newer_sha: str,
    require_approved_pair: bool = False,
) -> EquivalenceResult:
    """Verify Git-object equivalence between two experimentally validated tips.

    ``older_sha`` is the Fast/bare-metal recorded commit; ``newer_sha`` is the VM
    recorded commit (must be a descendant under this policy).
    """
    root = Path(repo).resolve()
    reasons: List[str] = []
    details: Dict[str, Any] = {
        "policy_version": EQUIVALENCE_POLICY_VERSION,
        "schema": EQUIVALENCE_SCHEMA,
        "repo": str(root),
    }

    if not (root / ".git").exists() and not (root / ".git").is_file():
        # Allow worktree .git file; still need git to work.
        probe = _git(root, "rev-parse", "--git-dir")
        if probe.returncode != 0:
            return EquivalenceResult(
                ok=False,
                reasons=["git_repository_unavailable"],
                details=details,
            )

    older = resolve_commit(root, older_sha)
    newer = resolve_commit(root, newer_sha)
    details["older_sha_requested"] = older_sha
    details["newer_sha_requested"] = newer_sha
    details["older_sha"] = older
    details["newer_sha"] = newer
    if not older:
        reasons.append("older_commit_unresolvable")
    if not newer:
        reasons.append("newer_commit_unresolvable")
    if reasons:
        return EquivalenceResult(ok=False, reasons=reasons, details=details)

    if not object_exists(root, older) or not object_exists(root, newer):
        reasons.append("git_objects_unavailable")
        return EquivalenceResult(ok=False, reasons=reasons, details=details)

    if require_approved_pair:
        if older != APPROVED_FAST_SHA:
            reasons.append(f"older_sha_not_approved_pair:{older}")
        if newer != APPROVED_VM_SHA:
            reasons.append(f"newer_sha_not_approved_pair:{newer}")

    if not is_ancestor(root, older, newer):
        reasons.append("ancestry_older_not_ancestor_of_newer")

    # Complete diff inventory.
    try:
        entries = _diff_name_status(root, older, newer)
    except RuntimeError as exc:
        return EquivalenceResult(
            ok=False, reasons=[str(exc)], details=details
        )
    details["changed_paths"] = []
    for st, path, new_path in entries:
        target = new_path or path
        details["changed_paths"].append(
            {
                "status": st,
                "path": path,
                "new_path": new_path,
                "allow_class": _path_allowed(target),
                "git_blob_oid_older": git_blob_oid(root, older, path) if path else None,
                "git_blob_oid_newer": git_blob_oid(root, newer, target) if target else None,
                "sha256_older": blob_sha256(root, older, path) if path else None,
                "sha256_newer": blob_sha256(root, newer, target) if target else None,
            }
        )
    for st, path, new_path in entries:
        reasons.extend(_classify_diff_entry(st, path, new_path))

    reasons.extend(_diff_raw_mode_changes(root, older, newer))

    # Required identical paths: blob hashes must match; missing at either tip fails.
    identical_report: List[Dict[str, Any]] = []
    for path in REQUIRED_IDENTICAL_PATHS:
        h_old = blob_sha256(root, older, path)
        h_new = blob_sha256(root, newer, path)
        identical_report.append(
            {"path": path, "sha256_older": h_old, "sha256_newer": h_new}
        )
        if h_old is None or h_new is None:
            reasons.append(f"required_path_missing:{path}")
        elif h_old != h_new:
            reasons.append(f"required_path_changed:{path}")
    details["required_identical"] = identical_report

    # Any other benchmark/ path change not already listed must fail.
    bench_diff = _git(root, "diff", "--name-only", older, newer, "--", "benchmark/")
    if bench_diff.returncode != 0:
        reasons.append("benchmark_diff_failed")
    else:
        for path in (bench_diff.stdout or "").splitlines():
            if not path:
                continue
            if path in ALLOWED_RUNTIME_DELTA_PATHS or path in ALLOWED_TEST_DELTA_PATHS:
                continue
            if path in REQUIRED_IDENTICAL_PATHS:
                continue
            # Unexpected benchmark change (e.g. new file under adapters/).
            reasons.append(f"unexpected_benchmark_path_change:{path}")

    # Deploy / packaging surfaces: any change fails closed.
    for scope in ("deploy/", "pyproject.toml", "setup.py", "setup.cfg"):
        scope_diff = _git(root, "diff", "--name-only", older, newer, "--", scope)
        if scope_diff.returncode == 0 and (scope_diff.stdout or "").strip():
            for path in scope_diff.stdout.splitlines():
                if path:
                    reasons.append(f"unexpected_deployment_or_packaging_change:{path}")

    # Semantic checks for allowed deltas when present.
    changed_set = {e[1] for e in entries} | {e[2] for e in entries if e[2]}
    if "benchmark/adapters/substrate.py" in changed_set:
        reasons.extend(_substrate_runtime_delta_ok(root, older, newer))
    elif older == APPROVED_FAST_SHA and newer == APPROVED_VM_SHA:
        reasons.append("approved_pair_missing_substrate_runtime_delta")

    if "benchmark/tests/test_workload_launch.py" in changed_set:
        reasons.extend(_test_delta_ok(root, newer))

    # Blob hashes for allowed deltas.
    delta_blobs: Dict[str, Any] = {}
    for path in sorted(ALLOWED_RUNTIME_DELTA_PATHS | ALLOWED_TEST_DELTA_PATHS):
        delta_blobs[path] = {
            "sha256_older": blob_sha256(root, older, path),
            "sha256_newer": blob_sha256(root, newer, path),
            "git_blob_oid_older": git_blob_oid(root, older, path),
            "git_blob_oid_newer": git_blob_oid(root, newer, path),
        }
    details["delta_blobs"] = delta_blobs

    commits = _git(root, "log", "--format=%H %s", f"{older}..{newer}")
    details["commits"] = [
        line for line in (commits.stdout or "").splitlines() if line.strip()
    ]

    unique_reasons = sorted(set(reasons))
    return EquivalenceResult(
        ok=not unique_reasons,
        reasons=unique_reasons,
        details=details,
    )


def build_equivalence_document(
    result: EquivalenceResult,
    *,
    experimentally_validated_fast_sha: str,
    experimentally_validated_vm_sha: str,
    verification_tool_git_sha: str,
    original_gate_hashes: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    """Serialize a re-verifiable equivalence certificate (never trust alone)."""
    details = dict(result.details)
    return {
        "schema": EQUIVALENCE_SCHEMA,
        "policy_version": EQUIVALENCE_POLICY_VERSION,
        "ok": bool(result.ok),
        "reasons": list(result.reasons),
        "experimentally_validated_fast_sha": experimentally_validated_fast_sha,
        "experimentally_validated_vm_sha": experimentally_validated_vm_sha,
        "verification_tool_git_sha": verification_tool_git_sha,
        "resolved_older_sha": details.get("older_sha"),
        "resolved_newer_sha": details.get("newer_sha"),
        "ancestry_verified": "ancestry_older_not_ancestor_of_newer"
        not in result.reasons,
        "allowed_runtime_delta_paths": sorted(ALLOWED_RUNTIME_DELTA_PATHS),
        "allowed_test_delta_paths": sorted(ALLOWED_TEST_DELTA_PATHS),
        "allowed_docs_prefixes": list(ALLOWED_DOCS_PREFIXES),
        "changed_paths": details.get("changed_paths") or [],
        "delta_blobs": details.get("delta_blobs") or {},
        "required_identical": details.get("required_identical") or [],
        "commits": details.get("commits") or [],
        "original_gate_file_sha256": dict(original_gate_hashes or {}),
        "note": (
            "Aggregate verification must re-run verify_stratum_code_equivalence "
            "against Git objects; do not trust ok=true in isolation. "
            "Experiments ran on experimentally_validated_* SHAs, not on "
            "verification_tool_git_sha."
        ),
        "details": details,
    }


def file_sha256(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_bound_original_gate_hashes(
    doc: Mapping[str, Any],
    *,
    gate_paths: Mapping[str, Path | str],
) -> List[str]:
    """Require certificate hashes to match the preserved original gate files."""
    reasons: List[str] = []
    stored = doc.get("original_gate_file_sha256") or {}
    if not isinstance(stored, Mapping) or not stored:
        reasons.append("equivalence_missing_original_gate_hashes")
        return reasons
    for key, path in gate_paths.items():
        expected = str(stored.get(key) or "").strip()
        if not expected:
            reasons.append(f"equivalence_missing_hash_for:{key}")
            continue
        p = Path(path)
        if not p.is_file():
            reasons.append(f"original_gate_file_missing:{key}")
            continue
        actual = file_sha256(p)
        if actual != expected:
            reasons.append(f"original_gate_hash_mismatch:{key}")
    # Both stratum keys must be present in the certificate for this campaign.
    for required in (
        "bare_metal_stratum_gate.json",
        "vm_stratum_gate.json",
    ):
        if required not in stored:
            reasons.append(f"equivalence_certificate_missing_gate_hash_key:{required}")
    return reasons


def reverify_equivalence_document(
    doc: Mapping[str, Any],
    *,
    repo: Path | str,
    original_gate_paths: Mapping[str, Path | str] | None = None,
) -> EquivalenceResult:
    """Independently re-validate a stored equivalence document via Git objects."""
    reasons: List[str] = []
    if doc.get("schema") != EQUIVALENCE_SCHEMA:
        reasons.append("equivalence_schema_mismatch")
    if doc.get("policy_version") != EQUIVALENCE_POLICY_VERSION:
        reasons.append("equivalence_policy_version_mismatch")
    # Never accept a bare ok flag without Git re-check.
    if "ok" in doc and "experimentally_validated_fast_sha" not in doc:
        reasons.append("equivalence_document_incomplete")
    older = str(doc.get("experimentally_validated_fast_sha") or "")
    newer = str(doc.get("experimentally_validated_vm_sha") or "")
    if not older or not newer:
        reasons.append("equivalence_document_missing_shas")
        return EquivalenceResult(ok=False, reasons=reasons, details={"stored": dict(doc)})

    live = verify_stratum_code_equivalence(
        repo=repo,
        older_sha=older,
        newer_sha=newer,
        require_approved_pair=False,
    )
    if not live.ok:
        reasons.extend(f"live:{r}" for r in live.reasons)
    # Stored ok must match live result; forged ok=true with failing live fails.
    if bool(doc.get("ok")) and not live.ok:
        reasons.append("stored_equivalence_ok_but_live_verification_failed")
    if live.ok and doc.get("ok") is False:
        reasons.append("stored_equivalence_ok_false_but_live_passed")
    # Resolved SHAs in the document must match live resolution.
    if str(doc.get("resolved_older_sha") or "") and str(
        doc.get("resolved_older_sha")
    ) != str(live.details.get("older_sha") or ""):
        reasons.append("stored_resolved_older_sha_mismatch")
    if str(doc.get("resolved_newer_sha") or "") and str(
        doc.get("resolved_newer_sha")
    ) != str(live.details.get("newer_sha") or ""):
        reasons.append("stored_resolved_newer_sha_mismatch")
    gate_hash_reasons: List[str] = []
    if original_gate_paths is not None:
        gate_hash_reasons = verify_bound_original_gate_hashes(
            doc, gate_paths=original_gate_paths
        )
        reasons.extend(gate_hash_reasons)
    return EquivalenceResult(
        ok=not reasons and live.ok,
        reasons=sorted(set(reasons)),
        details={
            "live": live.to_dict(),
            "stored_ok": doc.get("ok"),
            "original_gate_hash_reasons": gate_hash_reasons,
        },
    )
