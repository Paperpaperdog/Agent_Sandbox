"""Regression tests for Substrate runsc path / SSH / trace verification."""

from __future__ import annotations

import subprocess
import unittest
from typing import Any, Dict
from unittest.mock import patch

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.substrate import (
    SubstrateAdapter,
    actor_runsc_bin,
    actor_runsc_root,
    build_runsc_resolve_bash,
)


class RunscPathHelperTests(unittest.TestCase):
    def test_paths_use_actor_bundled_runsc_not_usr_bin(self) -> None:
        uid = "uid-abc"
        self.assertEqual(actor_runsc_root(uid), "/var/lib/ate/actors/uid-abc/runsc-state")
        self.assertEqual(
            actor_runsc_bin(uid),
            "/var/lib/ate/actors/uid-abc/sandbox-assets/gvisor/runsc",
        )
        script = build_runsc_resolve_bash(uid)
        self.assertIn("/runsc-state", script)
        self.assertIn("sandbox-assets/gvisor/runsc", script)
        self.assertNotIn("/usr/bin/runsc", script)
        self.assertIn("exit 3", script)


class SubstrateTraceVerifyTests(unittest.TestCase):
    def _handle(self, **meta: Any) -> LogicalHandle:
        base = {
            "actor": "actor-1",
            "actor_uid": "uid-1",
            "assigned_node": "virtual-worker",
            "base_url": "http://127.0.0.1:1/",
        }
        base.update(meta)
        return LogicalHandle(identity="actor-1", platform="substrate", meta=base)

    def test_resolves_internal_ip_and_uses_shared_runsc_root(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()
        expected = "a" * 64
        captured: Dict[str, Any] = {}

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            joined = " ".join(args)
            if "InternalIP" in joined:
                return subprocess.CompletedProcess(args, 0, "10.158.32.2", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            captured["node"] = node
            captured["script"] = script
            captured["ssh_user"] = ssh_user
            return subprocess.CompletedProcess(
                ["ssh"], 0, f"{expected}  /trace.json\n", ""
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, expected)

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["actual"], expected)
        self.assertEqual(captured["node"], "10.158.32.2")
        self.assertIn(actor_runsc_root("uid-1"), captured["script"])
        self.assertIn(actor_runsc_bin("uid-1"), captured["script"])
        self.assertNotIn("/usr/bin/runsc", captured["script"])
        self.assertEqual(result["ssh_target"], "10.158.32.2")
        self.assertEqual(result["runsc_root"], actor_runsc_root("uid-1"))

    def test_trace_mismatch_is_not_infra_error(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.0.0.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["ssh"], 0, ("b" * 64) + "  /trace.json\n", "")

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failure_class"], "trace_sha256_mismatch")

    def test_ssh_failure_is_verification_infra_error(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.0.0.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"], 255, "", "Permission denied (publickey)."
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failure_class"], "verification_infra_error")
        self.assertIn("Permission denied", result["error"])

    def test_missing_runtime_assets_surface_exit_3(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.0.0.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"], 3, "", "missing_runsc_or_root root=/x runsc="
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failure_class"], "verification_infra_error")
        self.assertIn("missing_runsc_or_root", result["error"])

    def test_missing_node_or_uid(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle(assigned_node="", actor_uid="")
        result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failure_class"], "verification_infra_error")
        self.assertIn("missing_node_or_actor_uid", result["error"])

    def test_runsc_cat_uses_same_ssh_helper(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        with (
            patch.object(adapter, "_node_ssh_target", return_value="10.1.2.3") as target,
            patch.object(
                adapter,
                "_ssh_on_node",
                return_value=subprocess.CompletedProcess(["ssh"], 0, "hello", ""),
            ) as ssh,
        ):
            content = adapter._runsc_cat("uid-9", "node-a", "edit_file.py")
        self.assertEqual(content, "hello")
        target.assert_called()
        ssh.assert_called_once()
        script = ssh.call_args.args[1]
        self.assertIn(actor_runsc_root("uid-9"), script)
        self.assertIn("/testbed/edit_file.py", script)

    def test_verify_trace_script_accepts_stdout_despite_runsc_exit_128(self) -> None:
        """gVisor often exits 128 after printing sha256sum; script must keep stdout."""
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()
        expected = "c" * 64
        captured: Dict[str, Any] = {}

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.158.32.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            captured["script"] = script
            # After the remote script fix, non-empty CONTENT yields exit 0.
            return subprocess.CompletedProcess(
                ["ssh"], 0, f"{expected}  /trace.json\n", ""
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, expected)

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["actual"], expected)
        script = captured["script"]
        self.assertIn('if [[ -n "$CONTENT" ]]', script)
        self.assertIn("sha256sum /trace.json", script)
        # Must not hard-fail solely on runsc's non-zero rc before checking CONTENT.
        self.assertLess(script.index('if [[ -n "$CONTENT" ]]'), script.index("runsc_trace_sha_failed"))


class MatrixPreserveAndProvenanceTests(unittest.TestCase):
    def test_matrix_refuses_without_preserve_dir(self) -> None:
        import os
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root)
        env["DRY_RUN"] = "0"
        env["REQUIRE_PRESERVE"] = "1"
        env.pop("PRESERVE_DIR", None)
        env["GIT_SHA"] = "deadbeef"
        env["KUBECONFIG"] = "/tmp/kube"
        proc = subprocess.run(
            ["bash", str(root / "benchmark/scripts/run_controlled_matrix.sh"), "validation"],
            cwd=str(root),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("PRESERVE_DIR", proc.stderr)

    def test_gate_rejects_empty_git_sha_for_repeats(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        from benchmark.validation.gate import verify_validation_gate

        gate = {
            "schema": "scenario_a_validation_gate_v1",
            "gate_pass": True,
            "full_campaign_gate": False,
            "git_sha": "",
            "image": "ghcr.io/x@sha256:abc",
            "config": "cfg",
            "config_sha256": "cfghash",
            "platforms": ["native_pod"],
            "modes": ["reference"],
            "expected_cell_count": 1,
            "cells": [
                {
                    "cell": "native_pod_reference_s1",
                    "verdict": "PASS",
                    "exit_code": 0,
                    "run_dir": "/tmp/x",
                }
            ],
            "environment": {"hostname": "h", "kubeconfig": "/tmp/kube"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "validation_gate.json"
            path.write_text(json.dumps(gate))
            result = verify_validation_gate(
                path,
                git_sha="",
                image="ghcr.io/x@sha256:abc",
                config_path="cfg",
                config_digest="cfghash",
                platforms=["native_pod"],
                modes=["reference"],
                environment={"hostname": "h", "kubeconfig": "/tmp/kube"},
            )
        self.assertFalse(result.ok)
        self.assertTrue(any("git_sha_missing" in r for r in result.reasons))


if __name__ == "__main__":
    unittest.main()
