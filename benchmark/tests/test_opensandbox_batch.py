"""Offline tests for the OpenSandbox Batch adapter."""

from __future__ import annotations

import json
import subprocess
import unittest
from typing import Any
from unittest.mock import patch

from benchmark.adapters.base import JobHandle, LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxSDK
from benchmark.adapters.opensandbox_batch import OpenSandboxBatchAdapter


class FakeExecution:
    def __init__(self, text: str, exit_code: int = 0) -> None:
        self.text = text
        self.exit_code = exit_code
        self.error = None


class FakeCommands:
    def __init__(self, outputs: list[FakeExecution] | None = None) -> None:
        self.outputs = list(outputs or [])
        self.calls: list[list[str]] = []

    def run(self, argv: list[str]) -> FakeExecution:
        self.calls.append(argv)
        if self.outputs:
            return self.outputs.pop(0)
        return FakeExecution("")


class FakeSandbox:
    def __init__(self, outputs: list[FakeExecution] | None = None) -> None:
        self.id = "sandbox-batch-1"
        self.commands = FakeCommands(outputs)
        self.destroyed = False
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def destroy(self) -> None:
        self.destroyed = True

    def get_info(self) -> dict[str, Any]:
        return {"status": {"state": "RUNNING"}}

    def get_metrics(self) -> dict[str, Any]:
        return {
            "cpu_count": 2,
            "cpu_used_percentage": 25,
            "memory_used_in_mib": 512,
        }


class FakeSandboxSync:
    created: dict[str, Any] = {}

    @classmethod
    def create(cls, image: str, **kwargs: Any) -> FakeSandbox:
        cls.created = {"image": image, **kwargs}
        return FakeSandbox()

    @classmethod
    def connect(cls, sandbox_id: str, **kwargs: Any) -> FakeSandbox:
        return FakeSandbox()


class FakeSandboxApiException(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class FakeManager:
    def get_sandbox_info(self, sandbox_id: str) -> dict[str, Any]:
        raise FakeSandboxApiException(404)

    def close(self) -> None:
        pass


class FakeManagerSync:
    @classmethod
    def create(cls, config: Any) -> FakeManager:
        return FakeManager()


class FakeConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs


class FakeIdlePolicy:
    @classmethod
    def model_validate(cls, value: dict[str, Any]) -> dict[str, Any]:
        return value


def fake_sdk() -> OpenSandboxSDK:
    return OpenSandboxSDK(
        SandboxSync=FakeSandboxSync,
        SandboxManagerSync=FakeManagerSync,
        ConnectionConfigSync=FakeConfig,
        IdlePolicy=FakeIdlePolicy,
        SandboxApiException=FakeSandboxApiException,
        version="test",
    )


class OpenSandboxBatchAdapterTests(unittest.TestCase):
    def test_acquire_uses_status_api_entrypoint_and_resources(self) -> None:
        adapter = OpenSandboxBatchAdapter(namespace="opensandbox", sdk=fake_sdk())
        cr = json.dumps({"metadata": {"uid": "uid-1"}})
        pods = json.dumps(
            {
                "items": [
                    {
                        "metadata": {
                            "name": "batch-pod-1",
                            "ownerReferences": [{"uid": "uid-1"}],
                        }
                    }
                ]
            }
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "batchsandbox"):
                return subprocess.CompletedProcess(args, 0, cr, "")
            if args[:2] == ("get", "pods"):
                return subprocess.CompletedProcess(args, 0, pods, "")
            raise AssertionError(args)

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        with patch(
            "benchmark.adapters.opensandbox_batch.resolve_pod_placement",
            return_value={
                "uid": "pod-uid-1",
                "node_ip": "10.0.0.1",
                "node_name": "node-1",
            },
        ), patch.object(adapter, "_capture_deployed_versions"), patch(
            "benchmark.adapters.placement.resolve_workload_node",
            return_value="node-1",
        ):
            handle = adapter.acquire(
                {
                    "image": "ghcr.io/example/sweperf@sha256:abc",
                    "digest_label": "test",
                    "resources": {"cpu": "2", "memory": "4Gi"},
                    "container_command": [
                        "python3",
                        "/status_api_shim.py",
                        "/trace.json",
                    ],
                }
            )

        self.assertEqual(handle.identity, "opensandbox/sandbox-batch-1")
        self.assertEqual(
            FakeSandboxSync.created["entrypoint"],
            ["python3", "/status_api_shim.py", "/trace.json"],
        )
        self.assertEqual(
            FakeSandboxSync.created["resource"], {"cpu": "2", "memory": "4Gi"}
        )
        self.assertEqual(
            FakeSandboxSync.created["resource_requests"],
            {"cpu": "2", "memory": "4Gi"},
        )
        self.assertEqual(handle.meta["batchsandbox_pod_names"], ["batch-pod-1"])
        self.assertEqual(handle.meta["node_name"], "node-1")

    def test_status_requires_structured_terminal_fields(self) -> None:
        fake = FakeSandbox(
            [
                FakeExecution(
                    '{"status":"COMPLETED","job_id":"job-1",'
                    '"exit_code":0,"completed_step":4}'
                )
            ]
        )
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk())
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={"sandbox_id": "sandbox-batch-1"},
        )
        result = adapter.status(
            handle,
            JobHandle(job_id="job-1", start_step=1, end_step=4),
        )
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["completed_step"], 4)

    def test_release_requires_cr_and_pod_notfound(self) -> None:
        fake = FakeSandbox()
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk())
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={
                "sandbox_id": "sandbox-batch-1",
                "namespace": "opensandbox",
                "batchsandbox_pod_names": ["batch-pod-1"],
            },
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'Error from server (NotFound): resource "sandbox-batch-1" not found',
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        with patch(
            "benchmark.adapters.opensandbox_batch.probe_pod_cgroup_reclaim",
            return_value={
                "physically_reclaimed": True,
                "cgroup_present": False,
            },
        ):
            result = adapter.release_with_reclaim(handle)

        self.assertTrue(fake.destroyed)
        self.assertTrue(result["logical_deleted"])
        self.assertTrue(result["physically_reclaimed"])

    def test_pause_transport_blocks_sdk_reconnect_during_idle(self) -> None:
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk())
        fake = FakeSandbox()
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={
                "sandbox_id": "sandbox-batch-1",
                "namespace": "opensandbox",
                "batchsandbox_pod_names": [],
            },
        )
        adapter.pause_transport()
        self.assertTrue(fake.closed)
        self.assertIsNone(adapter._sandbox)
        self.assertTrue(adapter._transport_paused)

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "batchsandbox"):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    json.dumps(
                        {
                            "metadata": {"uid": "uid-1"},
                            "status": {"phase": "Running"},
                        }
                    ),
                    "",
                )
            return subprocess.CompletedProcess(args, 1, "", "not used")

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        life = adapter.observe_lifecycle(handle)
        self.assertTrue(life.get("passive"))
        self.assertTrue(life.get("exists"))
        self.assertEqual(life.get("state"), "Running")
        self.assertEqual(life.get("source"), "kubernetes_batchsandbox_cr_pod")
        self.assertIsNone(life.get("unavailable_reason"))

        sample = adapter.sample_resources(handle)
        self.assertEqual(
            sample.get("unavailable_reason"),
            "opensandbox_batch_pod_names_missing_transport_paused",
        )

        with self.assertRaisesRegex(RuntimeError, "opensandbox_transport_paused"):
            adapter._current_sandbox(handle)

        # ensure_transport clears the pause and reconnects.
        with patch.object(adapter, "health", return_value={"ok": True}):
            out = adapter.ensure_transport(handle)
        self.assertFalse(adapter._transport_paused)
        self.assertIn("proxy_establish_s", out)

    def test_passive_lifecycle_unknown_when_kubectl_unavailable(self) -> None:
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={"sandbox_id": "sandbox-batch-1", "namespace": "opensandbox"},
        )

        def boom(*_a: object, **_k: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("kubectl")

        adapter._kubectl = boom  # type: ignore[method-assign]
        life = adapter.observe_lifecycle(handle)
        self.assertIsNone(life.get("exists"))
        self.assertIsNone(life.get("state"))
        self.assertIn("kubectl_unavailable", str(life.get("unavailable_reason")))
        self.assertTrue(life.get("passive"))

    def test_passive_lifecycle_notfound_is_exists_false(self) -> None:
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={"sandbox_id": "sandbox-batch-1", "namespace": "opensandbox"},
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'Error from server (NotFound): batchsandboxes "sandbox-batch-1" not found',
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        life = adapter.observe_lifecycle(handle)
        self.assertFalse(life.get("exists"))
        self.assertEqual(life.get("state"), "NotFound")

    def test_batch_sample_resources_prefers_pod_cgroup_while_paused(self) -> None:
        adapter = OpenSandboxBatchAdapter(sdk=fake_sdk(), ssh_user="root")
        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={
                "sandbox_id": "sandbox-batch-1",
                "namespace": "opensandbox",
                "batchsandbox_pod_names": ["batch-pod-1"],
                "batchsandbox_pod_placements": {
                    "batch-pod-1": {
                        "uid": "pod-uid-1",
                        "node_ip": "10.0.0.1",
                        "node_name": "node-1",
                    }
                },
            },
        )
        adapter._transport_paused = True
        adapter._sandbox = None
        with patch(
            "benchmark.adapters.opensandbox_batch.read_pod_cgroup_counters",
            return_value={
                "cpu_usage_seconds": 1.25,
                "memory_bytes": 4096,
                "source": "cgroup_v2_ssh",
            },
        ) as counters:
            out = adapter.sample_resources(handle)
        counters.assert_called_once()
        self.assertEqual(out["cpu_usage_seconds"], 1.25)
        self.assertEqual(out["source"], "opensandbox_batch_pod_cgroup_v2_ssh")
        self.assertFalse(out["cpu_usage_seconds_estimate"])
        self.assertEqual(out["accounting_boundary"], "opensandbox_batch_pod_cgroup")

    def test_prepare_skips_version_lookup_in_acquire_and_placement_failure_releases(
        self,
    ) -> None:
        adapter = OpenSandboxBatchAdapter(namespace="opensandbox", sdk=fake_sdk())

        def fake_deploy_versions(handle: LogicalHandle, **_k: Any) -> None:
            handle.meta["platform_versions"]["opensandbox-server"] = "v1.3.0"

        with (
            patch.object(
                adapter, "_capture_deployed_versions", side_effect=fake_deploy_versions
            ) as capture_ver,
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            prep = adapter.prepare({"namespace": "opensandbox"})
        self.assertEqual(prep["expected_node"], "node-1")
        self.assertEqual(prep["platform_versions"]["opensandbox-server"], "v1.3.0")
        capture_ver.assert_called_once()

        cr = json.dumps({"metadata": {"uid": "uid-1"}})
        pods = json.dumps(
            {
                "items": [
                    {
                        "metadata": {
                            "name": "batch-pod-1",
                            "ownerReferences": [{"uid": "uid-1"}],
                        }
                    }
                ]
            }
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "batchsandbox"):
                return subprocess.CompletedProcess(args, 0, cr, "")
            if args[:2] == ("get", "pods"):
                return subprocess.CompletedProcess(args, 0, pods, "")
            return subprocess.CompletedProcess(args, 0, "", "")

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        # 1) Normal acquire after prepare does not call _capture_deployed_versions again.
        with (
            patch.object(
                adapter,
                "_capture_deployed_versions",
                side_effect=AssertionError("must not capture versions inside acquire"),
            ),
            patch(
                "benchmark.adapters.opensandbox_batch.resolve_pod_placement",
                return_value={"uid": "p1", "node_ip": "10.0.0.1", "node_name": "node-1"},
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": "ghcr.io/example/sweperf@sha256:abc",
                    "resources": {"cpu": "2", "memory": "4Gi"},
                }
            )
        self.assertEqual(handle.meta["platform_versions"]["opensandbox-server"], "v1.3.0")

        # 2) Post-create placement mismatch releases the leaked sandbox before raising.
        with (
            patch.object(adapter, "release") as release_mock,
            patch(
                "benchmark.adapters.opensandbox_batch.resolve_pod_placement",
                return_value={
                    "uid": "p2",
                    "node_ip": "10.0.0.99",
                    "node_name": "control-plane-node",
                },
            ),
        ):
            with self.assertRaises(RuntimeError):
                adapter.acquire(
                    {
                        "image": "ghcr.io/example/sweperf@sha256:abc",
                        "resources": {"cpu": "2", "memory": "4Gi"},
                    }
                )
        release_mock.assert_called_once()

    def test_probe_first_command_and_distinct_reclaim_timestamps(self) -> None:
        from benchmark.adapters.base import POLL_MAX_S

        fake = FakeSandbox([FakeExecution("nonce-batch-7", exit_code=0)])
        adapter = OpenSandboxBatchAdapter(namespace="opensandbox", sdk=fake_sdk())
        adapter._sandbox = fake
        adapter._transport_up = True
        sleeps: list[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]
        ticks = iter([50.0, 50.1, 50.2, 50.3, 50.4, 50.5, 50.6, 50.8, 51.0, 51.2, 51.5])
        adapter._clock = lambda: next(ticks)  # type: ignore[method-assign]

        handle = LogicalHandle(
            platform="opensandbox_batch",
            identity="opensandbox/sandbox-batch-1",
            meta={
                "sandbox_id": "sandbox-batch-1",
                "namespace": "opensandbox",
                "batchsandbox_pod_names": ["batch-pod-1"],
                "batchsandbox_pod_placements": {
                    "batch-pod-1": {"uid": "p1", "node_ip": "10.0.0.1", "node_name": "n1"}
                },
            },
        )
        probe = adapter.probe_first_command(handle, "nonce-batch-7")
        self.assertTrue(probe["ok"])
        self.assertEqual(probe["stdout"], "nonce-batch-7")
        self.assertEqual(probe["transport"], "opensandbox_sdk_execd")

        cr_responses = iter(
            [
                subprocess.CompletedProcess(["kubectl"], 0, "still-there", ""),
                subprocess.CompletedProcess(
                    ["kubectl"],
                    1,
                    "",
                    'Error from server (NotFound): batchsandboxes "sandbox-batch-1" not found',
                ),
            ]
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "batchsandbox"):
                return next(cr_responses)
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'Error from server (NotFound): pods "batch-pod-1" not found',
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        with patch(
            "benchmark.adapters.opensandbox_batch.probe_pod_cgroup_reclaim",
            return_value={"physically_reclaimed": True, "cgroup_present": False},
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


if __name__ == "__main__":
    unittest.main()
