"""Regression tests for Substrate runsc path / SSH / trace verification."""

from __future__ import annotations

import subprocess
import unittest
from typing import Any, Dict
from unittest.mock import patch

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.substrate import (
    RUNSC_EXIT_128_SANDBOX_NOT_RUNNING,
    SubstrateAdapter,
    actor_runsc_bin,
    actor_runsc_root,
    build_runsc_resolve_bash,
    build_runsc_trace_verify_bash,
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

    def test_verify_trace_records_runsc_diag_and_accepts_exit_128(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()
        expected = "c" * 64

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.158.32.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            self.assertIn("sha256sum /trace.json", script)
            self.assertIn(RUNSC_EXIT_128_SANDBOX_NOT_RUNNING, script)
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                f"{expected}  /trace.json\n",
                f"RUNSC_DIAG rc=128 err=waiting on pid 3: {RUNSC_EXIT_128_SANDBOX_NOT_RUNNING}\n",
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, expected)

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["actual"], expected)
        self.assertEqual(result["runsc_exec_rc"], 128)
        self.assertTrue(result["runsc_exit_128_stdout_accepted"])
        self.assertIn(RUNSC_EXIT_128_SANDBOX_NOT_RUNNING, result["runsc_stderr"])

    def test_verify_trace_rejects_nonzero_without_valid_hash(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.0.0.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"],
                1,
                "",
                "RUNSC_DIAG rc=1 err=permission denied\nrunsc_trace_sha_failed rc=1 err=permission denied\n",
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failure_class"], "verification_infra_error")
        self.assertEqual(result["runsc_exec_rc"], 1)

    def test_verify_trace_rejects_malformed_hash_line(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        handle = self._handle()

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "10.0.0.2", "")

        def fake_ssh(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"], 0, "not-a-hash  /trace.json\n", "RUNSC_DIAG rc=0 err=\n"
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", side_effect=fake_ssh),
        ):
            result = adapter.verify_trace_sha256(handle, "a" * 64)
        self.assertFalse(result["ok"])
        self.assertIn("malformed_sha256sum_output", result["error"])


class RunscTraceVerifyBashTests(unittest.TestCase):
    """Execute the remote bash fragment against a fake runsc binary."""

    def _run_with_fake_runsc(self, fake_body: str, expected_sha: str) -> subprocess.CompletedProcess[str]:
        import os
        import tempfile
        from pathlib import Path

        uid = "uid-bash"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            actor = root / "var" / "lib" / "ate" / "actors" / uid
            state = actor / "runsc-state"
            runsc_dir = actor / "sandbox-assets" / "gvisor"
            state.mkdir(parents=True)
            runsc_dir.mkdir(parents=True)
            runsc = runsc_dir / "runsc"
            runsc.write_text("#!/bin/bash\n" + fake_body + "\n")
            runsc.chmod(0o755)
            script = build_runsc_trace_verify_bash(uid)
            # Rewrite absolute ATE paths to the temp tree.
            script = script.replace(f"/var/lib/ate/actors/{uid}", str(actor))
            return subprocess.run(
                ["bash", "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )

    def test_bash_accepts_exit_128_with_valid_sha_line(self) -> None:
        expected = "d" * 64
        fake = f"""echo '{expected}  /trace.json'
echo 'waiting on pid 3: {RUNSC_EXIT_128_SANDBOX_NOT_RUNNING}' >&2
exit 128
"""
        proc = self._run_with_fake_runsc(fake, expected)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip().split()[0], expected)
        self.assertIn("RUNSC_DIAG rc=128", proc.stderr)
        self.assertIn(RUNSC_EXIT_128_SANDBOX_NOT_RUNNING, proc.stderr)

    def test_bash_rejects_exit_128_without_sha_stdout(self) -> None:
        fake = f"""echo 'waiting on pid 3: {RUNSC_EXIT_128_SANDBOX_NOT_RUNNING}' >&2
exit 128
"""
        proc = self._run_with_fake_runsc(fake, "e" * 64)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("runsc_trace_sha_failed", proc.stderr)

    def test_bash_rejects_exit_1_even_with_sha_stdout(self) -> None:
        expected = "f" * 64
        fake = f"""echo '{expected}  /trace.json'
echo 'some other failure' >&2
exit 1
"""
        proc = self._run_with_fake_runsc(fake, expected)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("runsc_trace_sha_failed", proc.stderr)

    def test_bash_rejects_wrong_path_even_on_exit_0(self) -> None:
        expected = "a" * 64
        fake = f"""echo '{expected}  /other.json'
exit 0
"""
        proc = self._run_with_fake_runsc(fake, expected)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("runsc_trace_sha_failed", proc.stderr)

class SubstrateSandboxCgroupProbeTests(unittest.TestCase):
    def test_probe_defaults_disabled_and_skips_exec(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        self.assertFalse(adapter.probe_actor_sandbox_cgroup)
        handle = LogicalHandle(
            platform="substrate",
            identity="a/b",
            meta={"actor": "django-x", "actor_uid": "uid-1"},
        )

        def boom(*_a: object, **_k: object) -> subprocess.CompletedProcess[str]:
            raise AssertionError("kubectl must not run when probe disabled")

        with (
            patch.object(
                adapter,
                "_actor_json",
                return_value={
                    "metadata": {"uid": "uid-1"},
                    "status": {
                        "state": "ACTOR_STATE_RUNNING",
                        "workerAssignment": {"workerPod": "ns/worker"},
                        "assignedNode": "node-1",
                    },
                },
            ),
            patch.object(adapter, "_ate", return_value=subprocess.CompletedProcess([], 0, "", "")),
            patch(
                "benchmark.adapters.substrate.sample_native_pod_resources",
                return_value={
                    "cpu_usage_seconds": 1.0,
                    "memory_bytes": 2,
                    "source": "cgroup_v2_ssh",
                },
            ),
            patch.object(adapter, "_kubectl", side_effect=boom),
            patch.object(adapter, "_probe_actor_sandbox_cgroup", side_effect=boom),
        ):
            out = adapter.sample_resources(handle)
        self.assertEqual(out["source"], "worker_pod_cgroup_v2_ssh")
        self.assertEqual(
            out["actor_sandbox_cgroup"]["reason"], "actor_sandbox_cgroup_probe_disabled"
        )

    def test_probe_parses_leaf_counters_via_sh(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube", probe_actor_sandbox_cgroup=True
        )

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            joined = " ".join(args)
            if "exec" in joined:
                self.assertIn("/bin/sh", args)
                self.assertNotIn("bash", args)
                return subprocess.CompletedProcess(
                    args,
                    0,
                    "CANDIDATES\n/sys/fs/cgroup/abc-uid-1_sandbox\n"
                    "LEAF=/sys/fs/cgroup/abc-uid-1_sandbox\n"
                    "USAGE_USEC=2500000\nMEMORY_CURRENT=1048576\n",
                    "",
                )
            return subprocess.CompletedProcess(args, 0, "", "")

        with patch.object(adapter, "_kubectl", side_effect=fake_kubectl):
            got = adapter._probe_actor_sandbox_cgroup(
                namespace="scenario-a-sweperf",
                worker_pod="sweperf-xyz",
                actor_uid="uid-1",
            )
        self.assertTrue(got["available"], got)
        self.assertEqual(got["cpu_usage_seconds"], 2.5)
        self.assertEqual(got["memory_bytes"], 1048576)
        self.assertFalse(got["comparable_to_native_pod_workload_cgroup"])
        self.assertEqual(got["source"], "worker_pod_exec_sandbox_cgroup_v2_sh")

    def test_probe_reports_missing_shell(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube", probe_actor_sandbox_cgroup=True
        )

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'OCI runtime exec failed: exec: "/bin/sh": executable file not found',
            )

        with patch.object(adapter, "_kubectl", side_effect=fake_kubectl):
            got = adapter._probe_actor_sandbox_cgroup(
                namespace="ns", worker_pod="pod", actor_uid="uid"
            )
        self.assertFalse(got["available"])
        self.assertEqual(got["reason"], "worker_container_shell_missing")

    def test_probe_unavailable_when_exec_fails(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube", probe_actor_sandbox_cgroup=True
        )

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 1, "", "exec failed: transport")

        with patch.object(adapter, "_kubectl", side_effect=fake_kubectl):
            got = adapter._probe_actor_sandbox_cgroup(
                namespace="ns", worker_pod="pod", actor_uid="uid"
            )
        self.assertFalse(got["available"])
        self.assertIn("kubectl_exec_failed", got["reason"])

    def test_probe_permission_denied(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube", probe_actor_sandbox_cgroup=True
        )

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "PERMISSION_DENIED\n", "")

        with patch.object(adapter, "_kubectl", side_effect=fake_kubectl):
            got = adapter._probe_actor_sandbox_cgroup(
                namespace="ns", worker_pod="pod", actor_uid="uid"
            )
        self.assertFalse(got["available"])
        self.assertEqual(got["reason"], "permission_denied")

    def test_probe_host_path_success_skips_exec(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube", probe_actor_sandbox_cgroup=True
        )

        def boom_kubectl(*_a: object, **_k: object) -> subprocess.CompletedProcess[str]:
            raise AssertionError("kubectl exec must not run when host probe succeeds")

        host = subprocess.CompletedProcess(
            ["ssh"],
            0,
            "LEAF=/sys/fs/cgroup/x_sandbox\nUSAGE_USEC=1000000\nMEMORY_CURRENT=2\n",
            "",
        )
        with (
            patch.object(adapter, "_kubectl", side_effect=boom_kubectl),
            patch("benchmark.adapters.substrate.ssh_bash", return_value=host),
        ):
            got = adapter._probe_actor_sandbox_cgroup(
                namespace="ns",
                worker_pod="pod",
                actor_uid="uid",
                node_ip="10.0.0.1",
            )
        self.assertTrue(got["available"], got)
        self.assertEqual(got["source"], "host_ssh_sandbox_cgroup_v2")
        self.assertEqual(got["cpu_usage_seconds"], 1.0)


class SubstrateProbeAndReclaimTests(unittest.TestCase):
    def test_probe_first_command_runsc_fallback_and_distinct_reclaim_timestamps(
        self,
    ) -> None:
        from benchmark.adapters.base import POLL_MAX_S

        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube", reclaim_timeout_s=10.0)
        sleeps: list[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]
        ticks = iter([20.0, 20.1, 20.2, 20.35, 20.5, 20.9, 21.2])
        adapter._clock = lambda: next(ticks)  # type: ignore[method-assign]
        handle = LogicalHandle(
            platform="substrate",
            identity="scenario-a-sweperf/actor-1",
            meta={
                "actor": "actor-1",
                "actor_uid": "uid-1",
                "assigned_node": "node-1",
                "base_url": "http://127.0.0.1:18081",
            },
        )
        captured: Dict[str, str] = {}

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            captured["script"] = script
            return subprocess.CompletedProcess(["ssh"], 0, "nonce-sub-9", "")

        with (
            patch(
                "benchmark.adapters.substrate.urlopen",
                side_effect=OSError("proxy unavailable"),
            ),
            patch.object(adapter, "_ssh_on_node", side_effect=fake_ssh),
        ):
            probe = adapter.probe_first_command(handle, "nonce-sub-9")

        self.assertTrue(probe["ok"])
        self.assertEqual(probe["stdout"], "nonce-sub-9")
        self.assertEqual(probe["transport"], "runsc_exec")
        self.assertIn("rc -eq 128", captured["script"])

        ate_gets = iter(
            [
                subprocess.CompletedProcess(["kubectl-ate"], 0, "actor-1", ""),
                subprocess.CompletedProcess(
                    ["kubectl-ate"],
                    1,
                    "",
                    'Error from server (NotFound): actors "actor-1" not found',
                ),
            ]
        )

        def fake_ate(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return next(ate_gets)

        with (
            patch.object(adapter, "_stop_proxy"),
            patch.object(adapter, "_ate", side_effect=fake_ate),
            patch.object(
                adapter,
                "_ssh_on_node",
                return_value=subprocess.CompletedProcess(["ssh"], 0, "", ""),
            ),
        ):
            rel = adapter.release_with_reclaim(handle)

        self.assertTrue(rel["logical_deleted"])
        self.assertTrue(rel["physically_reclaimed"])
        self.assertIn("logical_deleted_t_mono_ns", rel)
        self.assertIn("reclaim_confirmed_t_mono_ns", rel)
        self.assertGreater(
            rel["reclaim_confirmed_t_mono_ns"], rel["logical_deleted_t_mono_ns"]
        )
        self.assertTrue(sleeps and all(s <= POLL_MAX_S for s in sleeps), sleeps)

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
