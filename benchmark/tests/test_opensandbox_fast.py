"""Offline tests for the OpenSandbox Fast adapter."""

from __future__ import annotations

import subprocess
import unittest
from typing import Any
from unittest.mock import patch

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxSDK
from benchmark.adapters.opensandbox_fast import OpenSandboxFastAdapter


class FakeSandbox:
    def __init__(self) -> None:
        self.id = "sandbox-fast-1"
        self.destroyed = False

    def close(self) -> None:
        pass

    def destroy(self) -> None:
        self.destroyed = True

    def get_info(self) -> dict[str, Any]:
        return {"status": {"state": "RUNNING"}}


class FakeSandboxSync:
    created: dict[str, Any] = {}

    @classmethod
    def create_from_template(
        cls, template_id: str, **kwargs: Any
    ) -> FakeSandbox:
        cls.created = {"template_id": template_id, **kwargs}
        return FakeSandbox()


class FakeSandboxApiException(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class FakeManager:
    template: dict[str, Any] = {}

    def get_template(self, template_id: str) -> dict[str, Any]:
        return self.template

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


class OpenSandboxFastAdapterTests(unittest.TestCase):
    def test_acquire_verifies_template_before_create_from_template(self) -> None:
        image = "ghcr.io/example/sweperf@sha256:abc"
        command = ["python3", "/status_api_shim.py", "/trace.json"]
        FakeManager.template = {
            "template_id": "tpl-1",
            "image": image,
            "entrypoint": command,
            "env": {"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
            "resourceLimits": {"cpu": "2", "memory": "4Gi", "disk": "2Gi"},
            "status": {"phase": "Succeeded"},
        }
        adapter = OpenSandboxFastAdapter(
            template_id="tpl-1",
            namespace="opensandbox-dataplane",
            sdk=fake_sdk(),
        )
        with (
            patch.object(adapter, "_capture_deployed_versions"),
            patch.object(
                adapter,
                "_capture_fast_host_reclaim_identities",
                return_value={"probe_status": "test_stub"},
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": image,
                    "digest_label": "test",
                    "resources": {"cpu": "2", "memory": "4Gi", "disk": "2Gi"},
                    "container_command": command,
                }
            )

        self.assertEqual(handle.identity, "opensandbox-dataplane/sandbox-fast-1")
        self.assertEqual(FakeSandboxSync.created["template_id"], "tpl-1")
        self.assertEqual(handle.meta["template_image"], image)

    def test_template_image_mismatch_fails_closed(self) -> None:
        FakeManager.template = {
            "template_id": "tpl-1",
            "image": "ghcr.io/example/different@sha256:abc",
            "entrypoint": ["python3", "/status_api_shim.py", "/trace.json"],
            "env": {"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
            "resourceLimits": {"cpu": "2", "memory": "4Gi", "disk": "2Gi"},
            "status": {"phase": "Succeeded"},
        }
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        with self.assertRaisesRegex(RuntimeError, "template image mismatch"):
            adapter.acquire(
                {
                    "image": "ghcr.io/example/sweperf@sha256:abc",
                    "resources": {"cpu": "2", "memory": "4Gi", "disk": "2Gi"},
                    "container_command": [
                        "python3",
                        "/status_api_shim.py",
                        "/trace.json",
                    ],
                }
            )

    def test_release_requires_fast_sandbox_cr_notfound(self) -> None:
        fake = FakeSandbox()
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
            },
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'Error from server (NotFound): sandboxes "sandbox-fast-1" not found',
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        result = adapter.release_with_reclaim(handle)

        self.assertTrue(fake.destroyed)
        self.assertTrue(result["logical_deleted"])
        self.assertIsNone(result["physically_reclaimed"])
        self.assertIn(
            result["unavailable_reason"],
            {
                "fast_host_firecracker_reclaim_probe_not_implemented",
                "fast_guest_host_cgroup_reclaim_not_probed",
            },
        )
        self.assertEqual(
            result["physical_boundary"],
            "fast_firecracker_guest_process_or_cgroup",
        )


if __name__ == "__main__":
    unittest.main()
