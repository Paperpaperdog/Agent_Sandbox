"""Launch-path authorization tests for equivalence-aware repeats."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from benchmark.validation.gate import (
    AGGREGATE_GATE_SCHEMA_EQUIVALENCE,
    BARE_METAL_STRATUM_PLATFORMS,
    FULL_CAMPAIGN_MODES,
    VM_STRATUM_PLATFORMS,
    build_aggregate_campaign_gate_document,
    build_stratum_gate_document,
    expected_execution_sha_for_stratum,
    resolve_execution_git_sha,
    verify_aggregate_campaign_gate,
)
from benchmark.validation.stratum_equivalence import (
    APPROVED_FAST_SHA,
    APPROVED_VM_SHA,
)


REPO = Path(__file__).resolve().parents[2]
AGG = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "aggregate_offline_20261215/aggregate_campaign_gate.json"
)
VM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json"
)
BM_GATE = (
    REPO
    / "research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10"
    / "preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json"
)


def _has_agg() -> bool:
    return AGG.is_file() and VM_GATE.is_file() and BM_GATE.is_file()


class ResolveExecutionShaTests(unittest.TestCase):
    def test_override_disagreeing_with_head_is_spoof(self) -> None:
        head, reasons = resolve_execution_git_sha(
            repo=REPO, git_sha_override="0" * 40
        )
        self.assertTrue(head)
        self.assertIn("git_sha_override_spoof_ne_head", reasons)


@unittest.skipUnless(_has_agg(), "aggregate offline artifacts missing")
class LiveAggregateLaunchPathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.paths = {
            "vm_stratum_gate.json": VM_GATE,
            "bare_metal_stratum_gate.json": BM_GATE,
        }

    def test_matrix_script_recognizes_equivalence_schema(self) -> None:
        text = (REPO / "benchmark/scripts/run_controlled_matrix.sh").read_text()
        self.assertIn("AGGREGATE_GATE_SCHEMA_EQUIVALENCE", text)
        self.assertIn(
            "schema in (AGGREGATE_GATE_SCHEMA, AGGREGATE_GATE_SCHEMA_EQUIVALENCE)",
            text,
        )
        doc = json.loads(AGG.read_text())
        self.assertEqual(doc["schema"], AGGREGATE_GATE_SCHEMA_EQUIVALENCE)

    def test_stratum_execution_sha_pins(self) -> None:
        doc = json.loads(AGG.read_text())
        self.assertEqual(
            expected_execution_sha_for_stratum(doc, stratum="vm"), APPROVED_VM_SHA
        )
        self.assertEqual(
            expected_execution_sha_for_stratum(doc, stratum="bare_metal"),
            APPROVED_FAST_SHA,
        )

    def test_positive_vm_and_fast_authorization(self) -> None:
        common = dict(
            image=doc_image(),
            config_digest=doc_config(),
            trace_sha256=doc_trace(),
            idle_duration_s=243,
            repo=REPO,
            original_gate_paths=self.paths,
        )
        vm = verify_aggregate_campaign_gate(
            AGG,
            git_sha=APPROVED_VM_SHA,
            repeat_stratum="vm",
            repeat_platforms=list(VM_STRATUM_PLATFORMS),
            **common,
        )
        self.assertTrue(vm.ok, vm.reasons)
        fast = verify_aggregate_campaign_gate(
            AGG,
            git_sha=APPROVED_FAST_SHA,
            repeat_stratum="bare_metal",
            repeat_platforms=list(BARE_METAL_STRATUM_PLATFORMS),
            **common,
        )
        self.assertTrue(fast.ok, fast.reasons)

    def test_wrong_execution_sha_and_missing_gate_paths_fail(self) -> None:
        common = dict(
            image=doc_image(),
            config_digest=doc_config(),
            trace_sha256=doc_trace(),
            idle_duration_s=243,
            repo=REPO,
        )
        bad = verify_aggregate_campaign_gate(
            AGG,
            git_sha=APPROVED_FAST_SHA,
            repeat_stratum="vm",
            repeat_platforms=list(VM_STRATUM_PLATFORMS),
            original_gate_paths=self.paths,
            **common,
        )
        self.assertFalse(bad.ok)
        self.assertTrue(
            any("execution_sha_ne_stratum_experimental_sha" in r for r in bad.reasons),
            bad.reasons,
        )
        missing_paths = verify_aggregate_campaign_gate(
            AGG,
            git_sha=APPROVED_VM_SHA,
            repeat_stratum="vm",
            repeat_platforms=list(VM_STRATUM_PLATFORMS),
            **common,
        )
        self.assertFalse(missing_paths.ok)
        self.assertIn(
            "original_gate_paths_required_for_repeat_authorization",
            missing_paths.reasons,
        )

    def test_tampered_original_gate_hash_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "vm_stratum_gate.json"
            fake.write_text("tampered\n")
            bad = verify_aggregate_campaign_gate(
                AGG,
                git_sha=APPROVED_VM_SHA,
                image=doc_image(),
                config_digest=doc_config(),
                trace_sha256=doc_trace(),
                idle_duration_s=243,
                repeat_stratum="vm",
                repeat_platforms=list(VM_STRATUM_PLATFORMS),
                repo=REPO,
                original_gate_paths={
                    "vm_stratum_gate.json": fake,
                    "bare_metal_stratum_gate.json": BM_GATE,
                },
            )
            self.assertFalse(bad.ok)
            self.assertTrue(
                any("original_gate_hash_mismatch" in r for r in bad.reasons),
                bad.reasons,
            )


def doc_image() -> str:
    return json.loads(AGG.read_text())["image"]


def doc_config() -> str:
    return json.loads(AGG.read_text())["config_sha256"]


def doc_trace() -> str:
    return json.loads(AGG.read_text())["trace_sha256"]


class SyntheticEquivalenceRepeatTests(unittest.TestCase):
    def test_exact_sha_aggregate_still_requires_matching_git_sha(self) -> None:
        def _stratum(stratum: str, sha: str) -> dict:
            platforms = (
                list(VM_STRATUM_PLATFORMS)
                if stratum == "vm"
                else list(BARE_METAL_STRATUM_PLATFORMS)
            )
            runs = []
            for p in platforms:
                for m in FULL_CAMPAIGN_MODES:
                    runs.append(
                        {
                            "run_dir": f"results/x/{p}_{m}_s1",
                            "exit_code": 0,
                            "acceptance": {"verdict": "PASS"},
                        }
                    )
            return build_stratum_gate_document(
                stratum=stratum,
                matrix_report={
                    "campaign": "t",
                    "finished_utc": "2026-12-15T00:00:00Z",
                    "gate_pass": True,
                    "runs": runs,
                },
                matrix_meta={},
                git_sha=sha,
                image="img@sha256:dead",
                config_path="cfg.yaml",
                config_digest="c" * 64,
                modes=list(FULL_CAMPAIGN_MODES),
                environment={
                    "hostname": "h",
                    "kubeconfig": "/tmp/k",
                    "stratum_host_class": stratum,
                },
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )

        sha = "a" * 40
        vm = _stratum("vm", sha)
        bm = _stratum("bare_metal", sha)
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha=sha,
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agg.json"
            path.write_text(json.dumps(agg))
            ok = verify_aggregate_campaign_gate(
                path,
                git_sha=sha,
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
                repeat_stratum="vm",
                repeat_platforms=list(VM_STRATUM_PLATFORMS),
            )
            self.assertTrue(ok.ok, ok.reasons)
            bad = verify_aggregate_campaign_gate(
                path,
                git_sha="b" * 40,
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
                repeat_stratum="vm",
                repeat_platforms=list(VM_STRATUM_PLATFORMS),
            )
            self.assertFalse(bad.ok)
            self.assertIn("git_sha_mismatch", bad.reasons)


if __name__ == "__main__":
    unittest.main()
