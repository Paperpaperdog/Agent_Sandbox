"""Tests for Scenario A workload placement helpers and preflight."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from benchmark.adapters.placement import (
    apply_node_selector,
    batchsandbox_template_yaml,
    qos_class,
    select_workload_node,
    verify_placement,
)
from benchmark.validation.placement_preflight import (
    evaluate_credential_preflight,
    evaluate_placement_preflight,
)


def _node(name: str, *, control_plane: bool = False, ready: bool = True) -> dict:
    labels = {}
    if control_plane:
        labels["node-role.kubernetes.io/control-plane"] = ""
    return {
        "metadata": {"name": name, "labels": labels},
        "status": {
            "conditions": [{"type": "Ready", "status": "True" if ready else "False"}],
            "allocatable": {"memory": "16Gi"},
        },
    }


class PlacementHelperTests(unittest.TestCase):
    def test_selects_first_ready_worker(self) -> None:
        nodes = {
            "items": [
                _node("cp", control_plane=True),
                _node("worker-a"),
                _node("worker-b"),
            ]
        }
        self.assertEqual(select_workload_node(nodes), "worker-a")

    def test_preferred_must_be_worker(self) -> None:
        nodes = {"items": [_node("cp", control_plane=True), _node("worker-a")]}
        with self.assertRaisesRegex(ValueError, "control-plane"):
            select_workload_node(nodes, preferred="cp")
        self.assertEqual(select_workload_node(nodes, preferred="worker-a"), "worker-a")

    def test_apply_node_selector(self) -> None:
        spec: dict = {}
        apply_node_selector(spec, "worker-a")
        self.assertEqual(
            spec["nodeSelector"], {"kubernetes.io/hostname": "worker-a"}
        )

    def test_batch_template_pins_worker_without_exists_toleration(self) -> None:
        text = batchsandbox_template_yaml("virtual-158-28-2")
        self.assertIn("kubernetes.io/hostname: virtual-158-28-2", text)
        self.assertNotIn("operator: \"Exists\"", text)
        self.assertNotIn("operator: Exists", text)

    def test_qos_guaranteed_when_requests_match_limits(self) -> None:
        res = {"cpu": "2", "memory": "4Gi"}
        self.assertEqual(qos_class(res, res), "Guaranteed")
        self.assertEqual(qos_class({"cpu": "1"}, {"cpu": "2"}), "Burstable")

    def test_verify_placement(self) -> None:
        verify_placement(
            actual_node="worker-a", expected_node="worker-a", platform="native_pod"
        )
        with self.assertRaisesRegex(RuntimeError, "expected worker"):
            verify_placement(
                actual_node="cp", expected_node="worker-a", platform="opensandbox_batch"
            )


class PlacementPreflightTests(unittest.TestCase):
    def test_offline_fixture_detects_capacity_and_worker(self) -> None:
        nodes = {
            "items": [
                _node("virtual-158-28-1", control_plane=True),
                _node("virtual-158-28-2"),
            ]
        }
        # Worker already holding ~15Gi requests → insufficient for 4Gi+512Mi.
        pods = {
            "items": [
                {
                    "metadata": {"namespace": "opensandbox-system"},
                    "spec": {
                        "nodeName": "virtual-158-28-2",
                        "containers": [
                            {
                                "resources": {
                                    "requests": {"memory": "12Gi"}
                                }
                            }
                        ],
                    },
                    "status": {"phase": "Running"},
                }
            ]
        }
        required = 4 * 1024**3 + 512 * 1024**2
        doc = evaluate_placement_preflight(
            nodes, pods, preferred="", required_bytes=required
        )
        self.assertEqual(doc["worker"], "virtual-158-28-2")
        self.assertFalse(doc["ok"])
        self.assertTrue(any("insufficient_free_memory" in r for r in doc["reasons"]))

    def test_credential_preflight_no_secret_leak(self) -> None:
        doc = evaluate_credential_preflight(
            ["opensandbox_batch"],
            environ={"OPEN_SANDBOX_DOMAIN": "localhost:8080"},
        )
        self.assertFalse(doc["ok"])
        dumped = json.dumps(doc)
        self.assertIn("OPEN_SANDBOX_API_KEY", dumped)
        self.assertNotIn("secret", dumped.lower())

    def test_cli_json_in(self) -> None:
        import subprocess

        root = Path(__file__).resolve().parents[2]
        fixture = {
            "environ": {
                "OPEN_SANDBOX_API_KEY": "x",
                "OPEN_SANDBOX_DOMAIN": "localhost:8080",
            },
            "nodes": {
                "items": [
                    _node("cp", control_plane=True),
                    _node("worker-a"),
                ]
            },
            "pods": {"items": []},
            "preferred": "worker-a",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fix.json"
            path.write_text(json.dumps(fixture), encoding="utf-8")
            proc = subprocess.run(
                [
                    "python3",
                    str(root / "benchmark/scripts/placement_preflight.py"),
                    "--json-in",
                    str(path),
                    "--platforms",
                    "opensandbox_batch",
                    "--apply-batch-template",
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                env={**dict(**__import__("os").environ), "PYTHONPATH": str(root)},
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["placement"]["worker"], "worker-a")
        self.assertTrue(doc["batch_template"]["dry_run"])


if __name__ == "__main__":
    unittest.main()
