"""Regression tests for VM / bare-metal stratum and aggregate campaign gates."""

from __future__ import annotations

import json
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
    verify_stratum_gate,
)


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
        "finished_utc": "2026-12-14T00:00:00Z",
        "gate_pass": pass_all,
        "runs": runs,
    }


class StratumGateTests(unittest.TestCase):
    def test_vm_stratum_expects_eight_cells(self) -> None:
        platforms = list(VM_STRATUM_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
        self.assertEqual(len(expected_cell_ids(platforms, modes)), 8)
        doc = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(platforms, modes),
            matrix_meta={"hostname": "vm-host", "kubeconfig": "/tmp/k", "workload_variant": "ghcr"},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm-host",
                "kubeconfig": "/tmp/k",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertEqual(doc["schema"], "scenario_a_stratum_validation_gate_v1")
        self.assertEqual(doc["stratum"], "vm")
        self.assertTrue(doc["gate_pass"])
        self.assertEqual(doc["expected_cell_count"], 8)

    def test_bare_metal_stratum_expects_two_cells(self) -> None:
        platforms = list(BARE_METAL_STRATUM_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
        self.assertEqual(len(expected_cell_ids(platforms, modes)), 2)
        doc = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(platforms, modes),
            matrix_meta={"hostname": "bm", "kubeconfig": "/tmp/k"},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/k",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertEqual(doc["stratum"], "bare_metal")
        self.assertEqual(doc["expected_cell_count"], 2)
        self.assertTrue(doc["gate_pass"])

    def test_verify_stratum_rejects_fail_and_duplicate(self) -> None:
        platforms = list(BARE_METAL_STRATUM_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
        report = _matrix_report(platforms, modes, pass_all=False)
        # Inject duplicate cell.
        report["runs"].append(report["runs"][0])
        doc = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=report,
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/k",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(doc["gate_pass"])
        self.assertTrue(doc["duplicate_cells"])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "gate.json"
            path.write_text(json.dumps(doc))
            result = verify_stratum_gate(
                path,
                stratum="bare_metal",
                git_sha="abc",
                image="img@sha256:dead",
                config_path="cfg.yaml",
                config_digest="c" * 64,
                modes=modes,
                environment={
                    "hostname": "bm",
                    "kubeconfig": "/tmp/k",
                    "stratum_host_class": "bare_metal",
                },
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )
        self.assertFalse(result.ok)
        joined = " ".join(result.reasons)
        self.assertTrue(
            "stratum_gate_not_pass" in joined
            or "cell_not_pass" in joined
            or "stratum_duplicate_cells" in joined,
            result.reasons,
        )

    def test_aggregate_requires_both_strata_matching_contract(self) -> None:
        modes = list(FULL_CAMPAIGN_MODES)
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(list(VM_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/kvm",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        bm = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(list(BARE_METAL_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/kbm",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertTrue(agg["gate_pass"], agg)
        self.assertTrue(agg["full_campaign_gate"])

        # Mismatched image across strata must fail.
        bm_bad = dict(bm)
        bm_bad["image"] = "img@sha256:other"
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm_bad,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        self.assertTrue(any("image" in r for r in bad["reasons"]), bad["reasons"])

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "aggregate.json"
            path.write_text(json.dumps(agg))
            ok = verify_aggregate_campaign_gate(
                path,
                git_sha="abc",
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )
            self.assertTrue(ok.ok, ok.reasons)
            path.write_text(json.dumps(bad))
            no = verify_aggregate_campaign_gate(
                path,
                git_sha="abc",
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )
            self.assertFalse(no.ok)

    def test_aggregate_rejects_missing_file(self) -> None:
        result = verify_aggregate_campaign_gate(
            "/tmp/does-not-exist-aggregate-gate.json",
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(result.ok)
        self.assertIn("aggregate_gate_report_missing", result.reasons)

    def test_stratum_rejects_missing_host_class_and_stale_sha(self) -> None:
        platforms = list(BARE_METAL_STRATUM_PLATFORMS)
        modes = list(FULL_CAMPAIGN_MODES)
        doc = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(platforms, modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/k",
                # intentionally omit stratum_host_class
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "gate.json"
            path.write_text(json.dumps(doc))
            missing = verify_stratum_gate(
                path,
                stratum="bare_metal",
                git_sha="abc",
                image="img@sha256:dead",
                config_path="cfg.yaml",
                config_digest="c" * 64,
                modes=modes,
                environment={"hostname": "bm", "kubeconfig": "/tmp/k"},
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )
            self.assertFalse(missing.ok)
            self.assertIn("environment_stratum_host_class_missing", missing.reasons)

            # Stale git SHA must fail.
            doc2 = dict(doc)
            doc2["environment"] = {
                "hostname": "bm",
                "kubeconfig": "/tmp/k",
                "stratum_host_class": "bare_metal",
            }
            path.write_text(json.dumps(doc2))
            stale = verify_stratum_gate(
                path,
                stratum="bare_metal",
                git_sha="different",
                image="img@sha256:dead",
                config_path="cfg.yaml",
                config_digest="c" * 64,
                modes=modes,
                environment={
                    "hostname": "bm",
                    "kubeconfig": "/tmp/k",
                    "stratum_host_class": "bare_metal",
                },
                trace_sha256="t" * 64,
                idle_duration_s=243,
            )
            self.assertFalse(stale.ok)
            self.assertTrue(
                any("git_sha" in r for r in stale.reasons),
                stale.reasons,
            )

    def test_aggregate_rejects_missing_cell_exit_and_run_dir(self) -> None:
        modes = list(FULL_CAMPAIGN_MODES)
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(list(VM_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/kvm",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        bm = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(list(BARE_METAL_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/kbm",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        # Corrupt one VM cell: nonzero exit and empty run_dir.
        vm = dict(vm)
        vm["cells"] = [dict(c) for c in vm["cells"]]
        vm["cells"][0]["exit_code"] = 1
        vm["cells"][0]["run_dir"] = ""
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        joined = " ".join(bad["reasons"])
        self.assertIn("vm_cell_nonzero_exit", joined)
        self.assertIn("vm_cell_missing_run_dir", joined)

    def test_aggregate_rejects_repeat_platforms_outside_authorized_stratum(self) -> None:
        modes = list(FULL_CAMPAIGN_MODES)
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(list(VM_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/kvm",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        bm = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(list(BARE_METAL_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/kbm",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        agg = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertTrue(agg["gate_pass"], agg["reasons"])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "aggregate.json"
            path.write_text(json.dumps(agg))
            # Mixing Fast into a VM repeat must fail.
            mixed = verify_aggregate_campaign_gate(
                path,
                git_sha="abc",
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
                repeat_stratum="vm",
                repeat_platforms=list(VM_STRATUM_PLATFORMS) + ["opensandbox_fast"],
            )
            self.assertFalse(mixed.ok)
            self.assertTrue(
                any("repeat" in r for r in mixed.reasons),
                mixed.reasons,
            )
            # Exact VM stratum authorize OK.
            ok = verify_aggregate_campaign_gate(
                path,
                git_sha="abc",
                image="img@sha256:dead",
                config_digest="c" * 64,
                trace_sha256="t" * 64,
                idle_duration_s=243,
                repeat_stratum="vm",
                repeat_platforms=list(VM_STRATUM_PLATFORMS),
            )
            self.assertTrue(ok.ok, ok.reasons)

    def test_aggregate_rejects_durable_artifacts_not_verified(self) -> None:
        modes = list(FULL_CAMPAIGN_MODES)
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(list(VM_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/kvm",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        bm = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=_matrix_report(list(BARE_METAL_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "bm",
                "kubeconfig": "/tmp/kbm",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        vm = dict(vm)
        vm["preserve"] = {
            "verified": False,
            "preserve_dir": "/nfs/x",
            "matrix_report": "/nfs/x/matrix_report.json",
            "validation_gate": "/nfs/x/vm_stratum_gate.json",
        }
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        self.assertTrue(
            any("durable_artifacts_not_verified" in r for r in bad["reasons"]),
            bad["reasons"],
        )

    def test_aggregate_rejects_incomplete_bare_metal(self) -> None:
        modes = list(FULL_CAMPAIGN_MODES)
        vm = build_stratum_gate_document(
            stratum="vm",
            matrix_report=_matrix_report(list(VM_STRATUM_PLATFORMS), modes),
            matrix_meta={},
            git_sha="abc",
            image="img@sha256:dead",
            config_path="cfg.yaml",
            config_digest="c" * 64,
            modes=modes,
            environment={
                "hostname": "vm",
                "kubeconfig": "/tmp/kvm",
                "stratum_host_class": "vm",
            },
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        # Incomplete bare-metal: empty platforms / failing gate.
        bm = {
            "schema": "scenario_a_stratum_validation_gate_v1",
            "stratum": "bare_metal",
            "gate_pass": False,
            "git_sha": "abc",
            "image": "img@sha256:dead",
            "config_sha256": "c" * 64,
            "trace_sha256": "t" * 64,
            "idle_duration_s": 243,
            "platforms": [],
            "expected_cell_count": 0,
        }
        bad = build_aggregate_campaign_gate_document(
            vm_gate=vm,
            bare_metal_gate=bm,
            git_sha="abc",
            image="img@sha256:dead",
            config_digest="c" * 64,
            trace_sha256="t" * 64,
            idle_duration_s=243,
        )
        self.assertFalse(bad["gate_pass"])
        joined = " ".join(bad["reasons"])
        self.assertTrue(
            "bare_metal_gate_not_pass" in joined
            or "bare_metal_platforms_incomplete" in joined,
            bad["reasons"],
        )


if __name__ == "__main__":
    unittest.main()
