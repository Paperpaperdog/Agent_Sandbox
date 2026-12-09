"""Tests for the SIGs Agent Sandbox adapter."""

from __future__ import annotations

import json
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

        sample.assert_called_once_with(["kubectl"], "benchmark", "sweperf-test-pod")
        self.assertEqual(result["cpu_usage_seconds"], 2.5)
        self.assertEqual(result["source"], "cgroup_v2_ssh")


if __name__ == "__main__":
    unittest.main()
