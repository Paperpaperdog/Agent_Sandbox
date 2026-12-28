"""Regression tests for Scenario A cluster capacity preflight."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from benchmark.validation.capacity_preflight import (
    evaluate_memory_capacity,
    opensandbox_control_plane_summary,
    parse_k8s_quantity_to_bytes,
    sum_pod_memory_requests_on_node,
)

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "benchmark" / "scripts" / "cluster_capacity_preflight.py"
INSTALL_BATCH = ROOT / "deploy" / "opensandbox" / "install-batch.sh"
EXTRACT = ROOT / "benchmark" / "scripts" / "extract_scenario_a_cell_metrics.py"


class ParseQuantityTests(unittest.TestCase):
    def test_common_units(self) -> None:
        self.assertEqual(parse_k8s_quantity_to_bytes("512Mi"), 512 * 1024**2)
        self.assertEqual(parse_k8s_quantity_to_bytes("4Gi"), 4 * 1024**3)
        self.assertEqual(parse_k8s_quantity_to_bytes("0"), 0)


class CapacityVerdictTests(unittest.TestCase):
    def test_pass_when_free_meets_required(self) -> None:
        # ~16Gi alloc, 1Gi requested, need 4Gi+512Mi
        required = parse_k8s_quantity_to_bytes("4Gi") + parse_k8s_quantity_to_bytes(
            "512Mi"
        )
        v = evaluate_memory_capacity(
            allocatable_bytes=16 * 1024**3,
            requested_bytes=1024**3,
            required_bytes=required,
        )
        self.assertTrue(v.ok)
        self.assertEqual(v.reasons, ())

    def test_fail_on_opensandbox_default_footprint(self) -> None:
        # Reproduce Dec 14 FAIL: ~15.5Gi alloc, 12Gi OS control-plane requests.
        alloc = int(15.5 * 1024**3)
        requested = 12 * 1024**3
        required = parse_k8s_quantity_to_bytes("4Gi") + parse_k8s_quantity_to_bytes(
            "512Mi"
        )
        v = evaluate_memory_capacity(
            allocatable_bytes=alloc,
            requested_bytes=requested,
            required_bytes=required,
        )
        self.assertFalse(v.ok)
        self.assertTrue(any("insufficient_free_memory" in r for r in v.reasons))

    def test_pass_after_capacity_relief(self) -> None:
        alloc = int(15.5 * 1024**3)
        # gateway 512Mi + server 512Mi + ~64Mi controller ≈ 1098Mi class
        requested = 1098 * 1024**2
        required = parse_k8s_quantity_to_bytes("4Gi") + parse_k8s_quantity_to_bytes(
            "512Mi"
        )
        v = evaluate_memory_capacity(
            allocatable_bytes=alloc,
            requested_bytes=requested,
            required_bytes=required,
        )
        self.assertTrue(v.ok)


class PodRequestAggregationTests(unittest.TestCase):
    def test_sums_only_active_pods_on_node(self) -> None:
        pods = {
            "items": [
                {
                    "metadata": {"namespace": "opensandbox-system", "name": "gw-a"},
                    "spec": {
                        "nodeName": "worker",
                        "containers": [
                            {"resources": {"requests": {"memory": "4Gi"}}}
                        ],
                    },
                    "status": {"phase": "Running"},
                },
                {
                    "metadata": {"namespace": "opensandbox-system", "name": "gw-b"},
                    "spec": {
                        "nodeName": "worker",
                        "containers": [
                            {"resources": {"requests": {"memory": "4Gi"}}}
                        ],
                    },
                    "status": {"phase": "Running"},
                },
                {
                    "metadata": {"namespace": "opensandbox-system", "name": "done"},
                    "spec": {
                        "nodeName": "worker",
                        "containers": [
                            {"resources": {"requests": {"memory": "4Gi"}}}
                        ],
                    },
                    "status": {"phase": "Succeeded"},
                },
                {
                    "metadata": {"namespace": "kube-system", "name": "other"},
                    "spec": {
                        "nodeName": "cp",
                        "containers": [
                            {"resources": {"requests": {"memory": "1Gi"}}}
                        ],
                    },
                    "status": {"phase": "Running"},
                },
            ]
        }
        total = sum_pod_memory_requests_on_node(pods, "worker")
        self.assertEqual(total, 8 * 1024**3)
        summary = opensandbox_control_plane_summary(pods)
        self.assertEqual(summary["gw-a"]["replicas"], 1)
        self.assertEqual(summary["gw-b"]["replicas"], 1)
        self.assertEqual(
            summary["gw-a"]["request_bytes_total"] + summary["gw-b"]["request_bytes_total"],
            8 * 1024**3,
        )


class InstallBatchCapacityDefaultsTests(unittest.TestCase):
    def test_install_batch_encodes_capacity_relief(self) -> None:
        text = INSTALL_BATCH.read_text(encoding="utf-8")
        self.assertIn('OPENSANDBOX_GATEWAY_REPLICAS:-1', text)
        self.assertIn('OPENSANDBOX_GATEWAY_MEMORY_REQUEST:-512Mi', text)
        self.assertIn('OPENSANDBOX_SERVER_MEMORY_REQUEST:-512Mi', text)
        self.assertIn("APPLY_CAPACITY_RELIEF", text)
        self.assertIn("scale \"deploy/opensandbox-ingress-gateway\"", text)

    def test_install_batch_bash_syntax(self) -> None:
        subprocess.run(["bash", "-n", str(INSTALL_BATCH)], check=True)


class OfflineCliTests(unittest.TestCase):
    def test_json_in_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "in.json"
            path.write_text(
                json.dumps(
                    {
                        "allocatable_bytes": 16 * 1024**3,
                        "requested_bytes": 12 * 1024**3,
                    }
                )
            )
            proc = subprocess.run(
                [
                    "python3",
                    str(SCRIPT),
                    "--json-in",
                    str(path),
                    "--required-memory",
                    "4Gi",
                    "--margin-memory",
                    "512Mi",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            doc = json.loads(proc.stdout)
            self.assertFalse(doc["ok"])


class ExtractMetricsTests(unittest.TestCase):
    def test_extract_from_minimal_events(self) -> None:
        from benchmark.validation.extract_cell_metrics import extract_cell_metrics

        events = [
            {
                "name": "acquire_end",
                "payload": {"duration_s": 1.5, "ok": True},
            },
            {
                "name": "common_first_exec_latency",
                "payload": {"duration_s": 0.8},
            },
            {
                "name": "replay_cycle_1_end",
                "payload": {"duration_s": 1.1},
            },
            {
                "name": "verify_cycle_1_end",
                "payload": {"duration_s": 0.4},
            },
            {
                "name": "idle_end",
                "payload": {
                    "resource_integrals": {
                        "cpu_seconds": 0.03,
                        "memory_gib_seconds": 3.2,
                        "sample_count": 48,
                    },
                    "measurement_coverage": {
                        "cpu_coverage_ratio": 1.0,
                        "memory_coverage_ratio": 1.0,
                    },
                    "raw_resource_samples": [{"source": "cgroup_v2_ssh"}],
                },
            },
            {
                "name": "post_idle_checkpoint_verification_latency",
                "payload": {"duration_s": 0.25},
            },
            {
                "name": "cleanup_end",
                "payload": {"duration_s": 31.0, "ok": True},
            },
            {
                "name": "release",
                "payload": {
                    "identity": "benchmark/x",
                    "reclaim": {
                        "logical_deleted": True,
                        "physically_reclaimed": True,
                    },
                },
            },
        ]
        m = extract_cell_metrics(events)
        self.assertEqual(m["acquire_latency_s"], 1.5)
        self.assertEqual(m["first_exec_latency_s"], 0.8)
        self.assertEqual(m["cleanup_latency_s"], 31.0)
        self.assertEqual(m["idle_cpu_integral_s"], [0.03])
        self.assertEqual(m["resource_sources"], ["cgroup_v2_ssh"])
        self.assertTrue(m["reclaim"]["physically_reclaimed"])
        self.assertTrue(EXTRACT.is_file())

    def test_extract_guards_none_and_invalid_integrals(self) -> None:
        from benchmark.validation.extract_cell_metrics import extract_cell_metrics

        events = [
            {
                "name": "idle_end",
                "payload": {
                    "resource_integrals": {
                        "cpu_seconds": None,
                        "memory_gib_seconds": None,
                        "integrals_valid": False,
                        "sample_count": 3,
                    },
                    "measurement_coverage": {
                        "cpu_coverage_ratio": 0.0,
                        "memory_coverage_ratio": 0.0,
                    },
                },
            },
            {
                "name": "idle_end",
                "payload": {
                    "resource_integrals": {
                        "cpu_seconds": 0.75,
                        "memory_gib_seconds": 1.25,
                        "integrals_valid": False,
                        "sample_count": 4,
                    },
                    "measurement_coverage": {
                        "cpu_coverage_ratio": 0.5,
                        "memory_coverage_ratio": 0.5,
                    },
                },
            },
            {
                "name": "idle_end",
                "payload": {
                    "resource_integrals": {
                        "cpu_seconds": 0.2,
                        "memory_gib_seconds": 2.5,
                        "integrals_valid": True,
                        "sample_count": 6,
                    },
                    "measurement_coverage": {
                        "cpu_coverage_ratio": 1.0,
                        "memory_coverage_ratio": 1.0,
                    },
                },
            },
        ]
        m = extract_cell_metrics(events)
        self.assertEqual(m["idle_cpu_integral_s"], [0.2])
        self.assertEqual(m["idle_memory_gib_s"], [2.5])
        self.assertEqual(
            [c["integrals_valid"] for c in m["idle_measurement_coverage"]],
            [False, False, True],
        )


if __name__ == "__main__":
    unittest.main()
