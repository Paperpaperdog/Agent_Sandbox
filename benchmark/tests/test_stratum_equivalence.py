"""Regression tests for stratum-specific code equivalence and aggregate policy."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from benchmark.validation.gate import (
    BARE_METAL_STRATUM_PLATFORMS,
    FULL_CAMPAIGN_MODES,
    VM_STRATUM_PLATFORMS,
    build_aggregate_campaign_gate_document,
    build_stratum_gate_document,
    expected_cell_ids,
    verify_aggregate_campaign_gate,
)
from benchmark.validation.stratum_equivalence import (
    APPROVED_FAST_SHA,
    APPROVED_VM_SHA,
    EQUIVALENCE_POLICY_VERSION,
    build_equivalence_document,
    reverify_equivalence_document,
    verify_stratum_code_equivalence,
)


REPO = Path(__file__).resolve().parents[2]


def _has_approved_pair(repo: Path) -> bool:
    for sha in (APPROVED_FAST_SHA, APPROVED_VM_SHA):
        proc = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "-e", sha],
            capture_output=True,
        )
        if proc.returncode != 0:
            return False
    return True


def _matrix_report(platforms: list[str], modes: list[str], *, pass_all: bool = True) -> dict:
    runs = []
    for p in platforms:
        for m in modes:
            name = f"{p}_{m}_s1"
            runs.append(
                {
                    "run_dir": f"results/x/{name}",
                    "exit_code": 0 if pass_all else 1,
                    "acceptance": {"verdict": "PASS" if pass_all else "FAIL"},
                }
            )
    return {
        "campaign": "test",
        "finished_utc": "2026-12-15T00:00:00Z",
        "gate_pass": pass_all,
        "runs": runs,
    }


def _stratum(stratum: str, git_sha: str) -> dict:
    platforms = (
        list(VM_STRATUM_PLATFORMS)
        if stratum == "vm"
        else list(BARE_METAL_STRATUM_PLATFORMS)
    )
    host = "vm-host" if stratum == "vm" else "bm-host"
    return build_stratum_gate_document(
        stratum=stratum,
        matrix_report=_matrix_report(platforms, list(FULL_CAMPAIGN_MODES)),
        matrix_meta={"hostname": host, "kubeconfig": "/tmp/k"},
        git_sha=git_sha,
        image="img@sha256:deadbeef",
        config_path="cfg.yaml",
        config_digest="c" * 64,
        modes=list(FULL_CAMPAIGN_MODES),
        environment={
            "hostname": host,
            "kubeconfig": "/tmp/k",
            "stratum_host_class": stratum,
        },
        trace_sha256="t" * 64,
        idle_duration_s=243,
    )


@unittest.skipUnless(
    _has_approved_pair(REPO),
    "approved Fast/VM commits not present in this clone",
)
class ApprovedPairEquivalenceTests(unittest.TestCase):
    def test_approved_substrate_only_change_passes(self) -> None:
        result = verify_stratum_code_equivalence(
            repo=REPO,
            older_sha=APPROVED_FAST_SHA,
            newer_sha=APPROVED_VM_SHA,
            require_approved_pair=True,
        )
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.details["policy_version"], EQUIVALENCE_POLICY_VERSION)
        paths = {c["path"] for c in result.details["changed_paths"]}
        self.assertIn("benchmark/adapters/substrate.py", paths)

    def test_reverify_rejects_forged_ok_flag(self) -> None:
        live = verify_stratum_code_equivalence(
            repo=REPO,
            older_sha=APPROVED_FAST_SHA,
            newer_sha=APPROVED_VM_SHA,
        )
        self.assertTrue(live.ok, live.reasons)
        cert = build_equivalence_document(
            live,
            experimentally_validated_fast_sha=APPROVED_FAST_SHA,
            experimentally_validated_vm_sha=APPROVED_VM_SHA,
            verification_tool_git_sha="deadbeef",
        )
        # Tamper: keep ok=true but point VM SHA at HEAD (extra non-allowlisted
        # deltas vs Fast). Reverify must use Git objects, not the stored flag.
        head = subprocess.check_output(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True
        ).strip()
        forged = dict(cert)
        forged["experimentally_validated_vm_sha"] = head
        forged["ok"] = True
        bad = reverify_equivalence_document(forged, repo=REPO)
        self.assertFalse(bad.ok)
        self.assertTrue(
            any(
                "stored_equivalence_ok_but_live_verification_failed" in r
                or "live:" in r
                for r in bad.reasons
            ),
            bad.reasons,
        )

    def test_equivalence_aggregate_passes_and_exact_sha_still_works(self) -> None:
        live = verify_stratum_code_equivalence(
            repo=REPO,
            older_sha=APPROVED_FAST_SHA,
            newer_sha=APPROVED_VM_SHA,
        )
        cert = build_equivalence_document(
            live,
            experimentally_validated_fast_sha=APPROVED_FAST_SHA,
            experimentally_validated_vm_sha=APPROVED_VM_SHA,
            verification_tool_git_sha="toolsha",
        )
        vm = _stratum("vm", APPROVED_VM_SHA)
        bm = _stratum("bare_metal", APPROVED_FAST_SHA)
        # Align shared contract fields used by helper.
        for doc in (vm, bm):
            doc["image"] = "img@sha256:deadbeef"
            doc["config_sha256"] = "c" * 64
            doc["trace_sha256"] = "t" * 64
            doc["idle_duration_s"] = 243
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha=APPROVED_VM_SHA,
            image="img@sha256:deadbeef",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
            stratum_equivalence=cert,
            verification_tool_git_sha="toolsha",
            repo=REPO,
        )
        self.assertTrue(agg["gate_pass"], agg["reasons"])
        self.assertEqual(
            agg["schema"], "scenario_a_aggregate_campaign_gate_v1_equivalence"
        )
        self.assertEqual(agg["experimentally_validated_vm_sha"], APPROVED_VM_SHA)
        self.assertEqual(agg["experimentally_validated_fast_sha"], APPROVED_FAST_SHA)
        self.assertEqual(agg["verification_tool_git_sha"], "toolsha")
        self.assertFalse(agg.get("approve_repeats"))

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agg.json"
            path.write_text(json.dumps(agg))
            ok = verify_aggregate_campaign_gate(
                path,
                git_sha=APPROVED_VM_SHA,
                image="img@sha256:deadbeef",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
                repo=REPO,
            )
            self.assertTrue(ok.ok, ok.reasons)

        # Exact-SHA path still supported when SHAs match.
        same = APPROVED_VM_SHA
        vm2 = _stratum("vm", same)
        bm2 = _stratum("bare_metal", same)
        for doc in (vm2, bm2):
            doc["image"] = "img@sha256:deadbeef"
            doc["config_sha256"] = "c" * 64
            doc["trace_sha256"] = "t" * 64
        exact = build_aggregate_campaign_gate_document(
            vm_gate=vm2,
            bare_metal_gate=bm2,
            git_sha=same,
            image="img@sha256:deadbeef",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertTrue(exact["gate_pass"], exact["reasons"])
        self.assertEqual(exact["schema"], "scenario_a_aggregate_campaign_gate_v1")
        self.assertEqual(exact["provenance_policy"], "exact_git_sha_v1")


class SyntheticEquivalenceFailureTests(unittest.TestCase):
    def _clone_with_commits(self) -> tuple[Path, str, str]:
        """Create a tiny git repo with base + illegal Fast-touching commit."""
        td = Path(tempfile.mkdtemp(prefix="equiv-"))
        subprocess.check_call(["git", "init", "-q", str(td)])
        subprocess.check_call(
            ["git", "-C", str(td), "config", "user.email", "test@example.com"]
        )
        subprocess.check_call(
            ["git", "-C", str(td), "config", "user.name", "Test"]
        )
        # Minimal tree mimicking required paths.
        for rel in (
            "benchmark/adapters/opensandbox_fast.py",
            "benchmark/adapters/opensandbox_base.py",
            "benchmark/adapters/opensandbox_batch.py",
            "benchmark/adapters/native_pod.py",
            "benchmark/adapters/agent_sandbox.py",
            "benchmark/adapters/placement.py",
            "benchmark/adapters/workload_launch.py",
            "benchmark/adapters/base.py",
            "benchmark/adapters/substrate.py",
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
            "benchmark/tests/test_workload_launch.py",
        ):
            path = td / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if rel.endswith("substrate.py"):
                path.write_text(
                    "class SubstrateAdapter:\n"
                    "    def _ensure_pool_and_template(self):\n"
                    "        worker_pod_spec = {}\n"
                    "        apply_node_selector(worker_pod_spec, 'n')\n"
                    "        template = {'resources': {}, 'spec': worker_pod_spec}\n"
                    "    def other(self):\n"
                    "        return 1\n"
                )
            else:
                path.write_text(f"# {rel}\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "base"]
        )
        base = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        return td, base, base

    def tearDown(self) -> None:
        # Clean temp clones created by tests that stash path on self.
        root = getattr(self, "_tmp_repo", None)
        if root and Path(root).exists():
            shutil.rmtree(root, ignore_errors=True)

    def test_fast_adapter_change_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        fast = td / "benchmark/adapters/opensandbox_fast.py"
        fast.write_text(fast.read_text() + "\n# touch fast\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "touch fast"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("opensandbox_fast" in r for r in result.reasons), result.reasons
        )

    def test_config_change_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        cfg = td / "benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml"
        cfg.write_text(cfg.read_text() + "\n# touch\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "touch config"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(any("config" in r or "required_path_changed" in r for r in result.reasons), result.reasons)

    def test_requirements_change_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        req = td / "benchmark/requirements.txt"
        req.write_text(req.read_text() + "\n#dep\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "touch req"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("requirements" in r for r in result.reasons), result.reasons
        )

    def test_acceptance_logic_change_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        path = td / "benchmark/validation/acceptance.py"
        path.write_text(path.read_text() + "\n# touch acceptance\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "touch acceptance"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("acceptance" in r for r in result.reasons), result.reasons
        )

    def test_unexpected_addition_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        newbie = td / "benchmark/adapters/evil.py"
        newbie.write_text("x=1\n")
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "add evil"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("unexpected" in r and "evil" in r for r in result.reasons),
            result.reasons,
        )

    def test_deletion_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        (td / "benchmark/adapters/native_pod.py").unlink()
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "delete np"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("deletion" in r or "required_path_missing" in r for r in result.reasons),
            result.reasons,
        )

    def test_mode_change_fails(self) -> None:
        td, base, _ = self._clone_with_commits()
        self._tmp_repo = td
        target = td / "benchmark/scripts/run_controlled_matrix.sh"
        target.chmod(0o755)
        subprocess.check_call(["git", "-C", str(td), "add", "-A"])
        # Commit only if git sees a mode change.
        status = subprocess.check_output(
            ["git", "-C", str(td), "status", "--porcelain"], text=True
        )
        if not status.strip():
            self.skipTest("filesystem did not record mode change")
        subprocess.check_call(
            ["git", "-C", str(td), "commit", "-q", "-m", "mode"]
        )
        newer = subprocess.check_output(
            ["git", "-C", str(td), "rev-parse", "HEAD"], text=True
        ).strip()
        result = verify_stratum_code_equivalence(
            repo=td, older_sha=base, newer_sha=newer
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any("mode" in r or "required_path_changed" in r or "unexpected" in r for r in result.reasons),
            result.reasons,
        )

    def test_missing_git_objects_fail_closed(self) -> None:
        result = verify_stratum_code_equivalence(
            repo=REPO,
            older_sha="0" * 40,
            newer_sha="1" * 40,
        )
        self.assertFalse(result.ok)
        self.assertTrue(
            any(
                "unresolvable" in r or "unavailable" in r for r in result.reasons
            ),
            result.reasons,
        )

    def test_aggregate_does_not_trust_stored_equivalence_true(self) -> None:
        vm = _stratum("vm", "a" * 40)
        bm = _stratum("bare_metal", "b" * 40)
        for doc in (vm, bm):
            doc["image"] = "img@sha256:deadbeef"
            doc["config_sha256"] = "c" * 64
            doc["trace_sha256"] = "t" * 64
        forged_cert = {
            "schema": "scenario_a_stratum_code_equivalence_v1",
            "policy_version": EQUIVALENCE_POLICY_VERSION,
            "ok": True,
            "experimentally_validated_fast_sha": "b" * 40,
            "experimentally_validated_vm_sha": "a" * 40,
            "verification_tool_git_sha": "tool",
        }
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="a" * 40,
            image="img@sha256:deadbeef",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
            stratum_equivalence=forged_cert,
            verification_tool_git_sha="tool",
            repo=REPO,
        )
        self.assertFalse(agg["gate_pass"])
        self.assertTrue(
            any("equivalence" in r for r in agg["reasons"]), agg["reasons"]
        )


class AggregateCellFailureTests(unittest.TestCase):
    def test_failed_or_duplicate_cells_fail(self) -> None:
        platforms = list(VM_STRATUM_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
        report = _matrix_report(platforms, modes, pass_all=False)
        report["runs"].append(report["runs"][0])
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=report,
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/k",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(vm["gate_pass"])
        bm = _stratum("bare_metal", "abc")
        bm["image"] = vm["image"]
        bm["config_sha256"] = vm["config_sha256"]
        bm["trace_sha256"] = vm["trace_sha256"]
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertFalse(agg["gate_pass"])
        self.assertTrue(
            any("not_pass" in r or "duplicate" in r for r in agg["reasons"]),
            agg["reasons"],
        )

    def test_image_config_trace_idle_mismatch_fail(self) -> None:
        vm = _stratum("vm", "abc")
        bm = _stratum("bare_metal", "abc")
        bm["image"] = "img@sha256:other"
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        self.assertTrue(any("image" in r for r in bad["reasons"]))

        bm2 = _stratum("bare_metal", "abc")
        bm2["config_sha256"] = "d" * 64
        bm2["image"] = vm["image"]
        bad2 = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm2,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertTrue(any("config" in r for r in bad2["reasons"]))

        bm3 = _stratum("bare_metal", "abc")
        bm3["image"] = vm["image"]
        bm3["trace_sha256"] = "u" * 64
        bad3 = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm3,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertTrue(any("trace" in r for r in bad3["reasons"]))

        bm4 = _stratum("bare_metal", "abc")
        bm4["image"] = vm["image"]
        bm4["idle_duration_s"] = 100
        bad4 = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm4,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertTrue(any("idle" in r for r in bad4["reasons"]))

    def test_invalid_environment_strata_fail(self) -> None:
        vm = _stratum("vm", "abc")
        bm = _stratum("bare_metal", "abc")
        bm["image"] = vm["image"]
        bm["environment"]["stratum_host_class"] = "vm"  # wrong for bare_metal
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image=vm["image"],
            config_digest=vm["config_sha256"],
            trace_sha256=vm["trace_sha256"],
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        self.assertTrue(
            any("stratum_host_class" in r for r in bad["reasons"]), bad["reasons"]
        )


if __name__ == "__main__":
    unittest.main()
