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
        ), patch.object(adapter, "_capture_deployed_versions"):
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
        self.assertEqual(handle.meta["batchsandbox_pod_names"], ["batch-pod-1"])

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


if __name__ == "__main__":
    unittest.main()
