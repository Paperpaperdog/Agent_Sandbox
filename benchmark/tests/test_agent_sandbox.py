"""Tests for the SIGs Agent Sandbox adapter."""

from __future__ import annotations

import json
import os
import subprocess
import unittest
from unittest.mock import patch

from benchmark.adapters.agent_sandbox import AgentSandboxAdapter
from benchmark.adapters.base import JobHandle, LogicalHandle


class AgentSandboxAdapterTests(unittest.TestCase):
    def test_acquire_creates_digest_pinned_sandbox_with_replay_env(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        image = "ghcr.io/example/sweperf@sha256:abc"

        with (
            patch.object(adapter, "_kubectl") as kubectl,
            patch.object(
                adapter,
                "_wait_ready",
                return_value={"status": {"selector": "agents.x-k8s.io/sandbox-name-hash=123"}},
            ),
            patch.object(adapter, "_pod_name", return_value="sweperf-test-pod"),
            patch(
                "benchmark.adapters.agent_sandbox.resolve_pod_placement",
                return_value={
                    "uid": "uid-1",
                    "node_name": "node-1",
                    "node_ip": "10.0.0.1",
                },
            ),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": image,
                    "sandbox_name": "sweperf-test",
                    "resources": {"cpu": "2", "memory": "4Gi"},
                }
            )

        manifest = json.loads(kubectl.call_args.kwargs["input_text"])
        container = manifest["spec"]["podTemplate"]["spec"]["containers"][0]
        self.assertEqual(container["image"], image)
        self.assertEqual(
            container["env"],
            [{"name": "SWEPERF_DISABLE_INTERNAL_SLEEP", "value": "1"}],
        )
        self.assertEqual(handle.identity, "benchmark/sweperf-test")

    def test_pod_discovery_uses_selector_from_sandbox_status(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        sandbox_handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        selector = "agents.x-k8s.io/sandbox-name-hash=ab629740"

        with (
            patch.object(
                adapter,
                "_kubectl_json",
                return_value={"status": {"selector": selector}},
            ),
            patch.object(
                adapter,
                "_kubectl",
                return_value=subprocess.CompletedProcess(
                    args=["kubectl", "get", "pods"],
                    returncode=0,
                    stdout="sweperf-test-pod",
                    stderr="",
                ),
            ) as kubectl,
        ):
            pod_name = adapter._pod_name(sandbox_handle)

        self.assertEqual(pod_name, "sweperf-test-pod")
        command = kubectl.call_args.args
        self.assertEqual(command[command.index("-l") + 1], selector)

    def test_execute_range_posts_json_and_returns_job_handle(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        with patch.object(
            adapter,
            "_exec",
            return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout='{"job_id":"job-1"}',
                stderr="",
            ),
        ) as exec_cmd:
            job = adapter.execute_range(handle, 1, 4)

        self.assertEqual((job.job_id, job.start_step, job.end_step), ("job-1", 1, 4))
        shell_command = exec_cmd.call_args.args[-1]
        self.assertIn("/execute", shell_command)
        self.assertIn('{"start_step": 1, "end_step": 4}', shell_command)

    def test_terminal_status_fails_when_replay_command_exit_code_is_nonzero(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        job = JobHandle(job_id="job-1", start_step=5, end_step=8)
        summary = {
            "job_id": "job-1",
            "status": "COMPLETED",
            "completed_step": "8",
            "exit_code": "1",
        }

        with (
            patch.object(adapter, "_exec", return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout='{"status":"COMPLETED","job_id":"job-1"}',
                stderr="",
            )),
            patch.object(adapter, "_job_summary", return_value=summary),
        ):
            result = adapter.status(handle, job)

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["failure_class"], "replay_command_failure")
        self.assertEqual(result["exit_code"], 1)

    def test_terminal_status_accepts_zero_exit_and_full_step_progress(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        job = JobHandle(job_id="job-1", start_step=1, end_step=4)
        summary = {
            "job_id": "job-1",
            "status": "COMPLETED",
            "completed_step": "4",
            "exit_code": "0",
        }

        with (
            patch.object(adapter, "_exec", return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout='{"status":"COMPLETED","job_id":"job-1"}',
                stderr="",
            )),
            patch.object(adapter, "_job_summary", return_value=summary),
        ):
            result = adapter.status(handle, job)

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["completed_step"], 4)

    def test_terminal_status_prefers_structured_api_result(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        job = JobHandle(job_id="job-1", start_step=1, end_step=4)

        with (
            patch.object(adapter, "_exec", return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout=(
                    '{"status":"COMPLETED","job_id":"job-1",'
                    '"exit_code":0,"completed_step":4}'
                ),
                stderr="",
            )),
            patch.object(adapter, "_job_summary", side_effect=AssertionError("logs not needed")),
        ):
            result = adapter.status(handle, job)

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["completed_step"], 4)

    def test_terminal_status_fails_closed_without_log_summary(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        job = JobHandle(job_id="job-1", start_step=1, end_step=4)

        with (
            patch.object(adapter, "_exec", return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout='{"status":"COMPLETED","job_id":"job-1"}',
                stderr="",
            )),
            patch.object(adapter, "_job_summary", return_value=None),
        ):
            result = adapter.status(handle, job)

        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["failure_class"], "replay_exit_status_unavailable")

    def test_in_sandbox_verifier_returns_json_without_formatting_exception(self) -> None:
        adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        with patch.object(
            adapter,
            "_exec",
            return_value=subprocess.CompletedProcess(
                args=["kubectl", "exec"],
                returncode=0,
                stdout='{"ok":true,"detail":"pos_ok=True neg_rejected=True"}\n',
                stderr="",
            ),
        ) as exec_cmd:
            result = adapter.run_in_sandbox_django_validator(handle)

        self.assertTrue(result["ok"])
        self.assertIn("ValidationError", exec_cmd.call_args.args[-1])

    def test_resource_sampling_uses_backing_pod_cgroup_counters(self) -> None:
        # Ambient KUBECONFIG (set during live preflight) must not change this case.
        with patch.dict(os.environ, {"KUBECONFIG": ""}, clear=False):
            os.environ.pop("KUBECONFIG", None)
            adapter = AgentSandboxAdapter()
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        with (
            patch.object(adapter, "_pod_name", return_value="sweperf-test-pod"),
            patch(
                "benchmark.adapters.agent_sandbox.sample_native_pod_resources",
                return_value={
                    "cpu_usage_seconds": 2.5,
                    "memory_bytes": 1024,
                    "source": "cgroup_v2_ssh",
                },
            ) as sample,
        ):
            result = adapter.sample_resources(handle)

        sample.assert_called_once_with(
            ["kubectl"], "benchmark", "sweperf-test-pod", ssh_user="root"
        )
        self.assertEqual(result["cpu_usage_seconds"], 2.5)
        self.assertEqual(result["source"], "cgroup_v2_ssh")

    def test_resource_sampling_forwards_explicit_kubeconfig(self) -> None:
        adapter = AgentSandboxAdapter(kubeconfig="/etc/kubernetes/admin.conf")
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        with (
            patch.object(adapter, "_pod_name", return_value="sweperf-test-pod"),
            patch(
                "benchmark.adapters.agent_sandbox.sample_native_pod_resources",
                return_value={"cpu_usage_seconds": 1.0, "source": "cgroup_v2_ssh"},
            ) as sample,
        ):
            adapter.sample_resources(handle)
        sample.assert_called_once_with(
            ["kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf"],
            "benchmark",
            "sweperf-test-pod",
            ssh_user="root",
        )

    def test_release_probes_cgroup_and_does_not_equate_pod_notfound(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark", delete_timeout_s=0.01)
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={
                "namespace": "benchmark",
                "sandbox": "sweperf-test",
                "pod": "sweperf-test-pod",
                "pod_uid": "uid-1",
                "node_name": "node-1",
                "node_ip": "10.0.0.1",
            },
        )

        def fake_kubectl(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            if args[:2] == ("get", "pod"):
                return subprocess.CompletedProcess(
                    args, 1, "", 'Error from server (NotFound): pods "sweperf-test-pod" not found'
                )
            return subprocess.CompletedProcess(args, 0, "", "")

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch(
                "benchmark.adapters.agent_sandbox.probe_pod_cgroup_reclaim",
                return_value={
                    "physically_reclaimed": True,
                    "cgroup_present": False,
                },
            ) as probe,
        ):
            result = adapter.release_with_reclaim(handle)

        probe.assert_called_once_with("10.0.0.1", "uid-1", ssh_user="root")
        self.assertTrue(result["logical_deleted"])
        self.assertTrue(result["pod_reclaimed"])
        self.assertTrue(result["physically_reclaimed"])

    def test_release_ssh_failure_does_not_claim_physical_reclaim(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark", delete_timeout_s=0.01)
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={
                "namespace": "benchmark",
                "sandbox": "sweperf-test",
                "pod": "sweperf-test-pod",
                "pod_uid": "uid-1",
                "node_ip": "10.0.0.1",
            },
        )

        def fake_kubectl(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(
                args, 1, "", 'Error from server (NotFound): pods "x" not found'
            )

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch(
                "benchmark.adapters.agent_sandbox.probe_pod_cgroup_reclaim",
                return_value={
                    "physically_reclaimed": None,
                    "cgroup_present": None,
                    "unavailable_reason": "ssh_or_probe_failure",
                },
            ),
        ):
            result = adapter.release_with_reclaim(handle)
        self.assertTrue(result["pod_reclaimed"])
        self.assertIsNone(result["physically_reclaimed"])
        self.assertEqual(result["unavailable_reason"], "ssh_or_probe_failure")

    def test_prepare_caches_versions_and_skips_setup_in_acquire(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        kubectl_calls: list[tuple[str, ...]] = []

        def fake_kubectl(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
            kubectl_calls.append(args)
            if args[:1] == ("version",):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    json.dumps({"serverVersion": {"gitVersion": "v1.36.0"}}),
                    "",
                )
            return subprocess.CompletedProcess(args, 0, "", "")

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            prep = adapter.prepare({"namespace": "benchmark"})
        self.assertEqual(prep["expected_node"], "node-1")
        self.assertEqual(prep["platform_versions"]["kubernetes_server"], "v1.36.0")
        kubectl_calls.clear()

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch.object(
                adapter,
                "_wait_ready",
                return_value={"status": {"selector": "agents.x-k8s.io/sandbox-name-hash=123"}},
            ),
            patch.object(adapter, "_pod_name", return_value="sweperf-test-pod"),
            patch(
                "benchmark.adapters.agent_sandbox.resolve_pod_placement",
                return_value={"uid": "uid-1", "node_name": "node-1", "node_ip": "10.0.0.1"},
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": "ghcr.io/example/sweperf@sha256:abc",
                    "sandbox_name": "sweperf-test",
                }
            )
        self.assertFalse(any(c[:2] == ("create", "namespace") for c in kubectl_calls))
        self.assertFalse(any(c[:1] == ("version",) for c in kubectl_calls))
        self.assertEqual(handle.meta["platform_versions"]["kubernetes_server"], "v1.36.0")

    def test_probe_first_command_and_transport_error_contract(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={"namespace": "benchmark", "sandbox": "sweperf-test"},
        )
        with patch.object(
            adapter,
            "_exec",
            return_value=subprocess.CompletedProcess(["kubectl"], 0, "nonce-as-1", ""),
        ):
            probe = adapter.probe_first_command(handle, "nonce-as-1")
        self.assertTrue(probe["ok"])
        self.assertEqual(probe["stdout"], "nonce-as-1")
        self.assertEqual(probe["transport"], "kubectl_exec")

        with patch.object(adapter, "_exec", side_effect=RuntimeError("exec lost")):
            st = adapter.status(handle, JobHandle(job_id="j1", start_step=1, end_step=2))
            hl = adapter.health(handle)
        self.assertEqual(st["failure_class"], "transport_failure")
        self.assertEqual(hl["failure_class"], "transport_failure")

    def test_release_delete_failure_returns_structured_dict_and_wires_reclaim_timeout(
        self,
    ) -> None:
        from benchmark.adapters.base import POLL_MAX_S

        adapter = AgentSandboxAdapter(
            namespace="benchmark", delete_timeout_s=0.01, reclaim_timeout_s=5.0
        )
        handle = LogicalHandle(
            platform="agent_sandbox",
            identity="benchmark/sweperf-test",
            meta={
                "namespace": "benchmark",
                "sandbox": "sweperf-test",
                "pod": "sweperf-test-pod",
                "pod_uid": "uid-1",
                "node_ip": "10.0.0.1",
            },
        )
        with patch.object(
            adapter,
            "_kubectl",
            return_value=subprocess.CompletedProcess(
                ["kubectl"], 1, "", "api timeout"
            ),
        ):
            failed = adapter.release_with_reclaim(handle)
        self.assertFalse(failed["logical_deleted"])
        self.assertEqual(failed["unavailable_reason"], "delete_api_or_transport_failure")

        # Now succeed delete, require 2 pod-get polls (> delete_timeout_s=0.01, < reclaim_timeout_s=5.0),
        # and verify distinct LC10 / LC11 timestamps.
        sleeps: list[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]
        ticks = iter([100.0, 100.2, 100.25, 100.4, 100.5, 100.8, 101.0])
        adapter._clock = lambda: next(ticks)  # type: ignore[method-assign]
        pod_gets = iter(
            [
                subprocess.CompletedProcess(["kubectl"], 0, "pod-still-terminating", ""),
                subprocess.CompletedProcess(
                    ["kubectl"],
                    1,
                    "",
                    'Error from server (NotFound): pods "sweperf-test-pod" not found',
                ),
            ]
        )

        def fake_kubectl(*args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return next(pod_gets)

        with (
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch(
                "benchmark.adapters.agent_sandbox.probe_pod_cgroup_reclaim",
                return_value={"physically_reclaimed": True, "cgroup_present": False},
            ),
        ):
            ok = adapter.release_with_reclaim(handle)

        self.assertTrue(ok["logical_deleted"])
        self.assertTrue(ok["pod_reclaimed"])
        self.assertTrue(ok["physically_reclaimed"])
        self.assertIn("logical_deleted_t_mono_ns", ok)
        self.assertIn("reclaim_confirmed_t_mono_ns", ok)
        self.assertGreater(
            ok["reclaim_confirmed_t_mono_ns"], ok["logical_deleted_t_mono_ns"]
        )
        self.assertTrue(sleeps and all(s <= POLL_MAX_S for s in sleeps), sleeps)


if __name__ == "__main__":
    unittest.main()
