"""Offline tests for the OpenSandbox Fast adapter."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxSDK
from benchmark.adapters.opensandbox_fast import (
    OpenSandboxFastAdapter,
    build_fast_host_discover_script,
    build_fast_host_reclaim_script,
    build_fast_host_sample_script,
)
from benchmark.metrics.resources import ResourcePoint, summarize_window
from benchmark.validation.acceptance import evaluate_events
from benchmark.validation.gate import (
    BARE_METAL_STRATUM_PLATFORMS,
    build_stratum_gate_document,
    verify_stratum_gate,
)


class FakeSandbox:
    def __init__(self) -> None:
        self.id = "sandbox-fast-1"
        self.destroyed = False
        self.closed = False
        self.get_info_calls = 0
        self.get_metrics_calls = 0

    def close(self) -> None:
        self.closed = True

    def destroy(self) -> None:
        self.destroyed = True

    def get_info(self) -> dict[str, Any]:
        self.get_info_calls += 1
        return {"status": {"state": "RUNNING"}}

    def get_metrics(self) -> dict[str, Any]:
        self.get_metrics_calls += 1
        return {
            "cpu_count": 2,
            "cpu_used_percentage": 12.5,
            "memory_used_in_mib": 256,
        }


class FakeSandboxSync:
    created: dict[str, Any] = {}
    connect_calls: int = 0
    connect_sandbox: FakeSandbox | None = None

    @classmethod
    def create_from_template(
        cls, template_id: str, **kwargs: Any
    ) -> FakeSandbox:
        cls.created = {"template_id": template_id, **kwargs}
        return FakeSandbox()

    @classmethod
    def connect(cls, sandbox_id: str, **kwargs: Any) -> FakeSandbox:
        cls.connect_calls += 1
        return cls.connect_sandbox or FakeSandbox()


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


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def fake_sdk() -> OpenSandboxSDK:
    FakeSandboxSync.connect_calls = 0
    FakeSandboxSync.connect_sandbox = None
    return OpenSandboxSDK(
        SandboxSync=FakeSandboxSync,
        SandboxManagerSync=FakeManagerSync,
        ConnectionConfigSync=FakeConfig,
        IdlePolicy=FakeIdlePolicy,
        SandboxApiException=FakeSandboxApiException,
        version="test",
    )


def _fast_cr_json(
    *,
    uid: str = "cr-uid-fast-1",
    node_name: str = "paradoxe-24.rennes.grid5000.fr",
    host_ip: str = "172.16.100.24",
    phase: str = "Running",
    extra_status: dict[str, Any] | None = None,
) -> str:
    status: dict[str, Any] = {"phase": phase}
    if node_name:
        status["nodeName"] = node_name
    if host_ip:
        status["hostIP"] = host_ip
    if extra_status:
        status.update(extra_status)
    return json.dumps(
        {
            "metadata": {"name": "sandbox-fast-1", "uid": uid},
            "status": status,
        }
    )


def _fast_idle_events(
    *,
    physically_reclaimed: Any = True,
    reclaim_reason: str | None = None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "seq": 1,
            "name": "run_begin",
            "t_mono": 0.0,
            "payload": {
                "platform": "opensandbox_fast",
                "mode": "idle",
                "image": "ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724",
                "digest_label": "ghcr_public_rebuilt_status_api_v1",
            },
        },
        {
            "seq": 2,
            "name": "acquire",
            "t_mono": 1.0,
            "payload": {
                "platform": "opensandbox_fast",
                "identity": "opensandbox-dataplane/sandbox-fast-1",
                "meta": {
                    "image": "ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724",
                    "digest_label": "ghcr_public_rebuilt_status_api_v1",
                },
            },
        },
        {
            "seq": 3,
            "name": "trace_sha256_verify",
            "t_mono": 1.2,
            "payload": {"ok": True, "actual": "abc", "expected": "abc"},
        },
        {
            "seq": 4,
            "name": "resource_sample",
            "t_mono": 1.5,
            "payload": {
                "tag": "post_acquire",
                "sample": {
                    "cpu_usage_seconds": 0.4,
                    "memory_bytes": 268435456.0,
                    "source": "opensandbox_fast_firecracker_cgroup_v2_ssh",
                    "accounting_boundary": "opensandbox_fast_host_firecracker_cgroup",
                    "cpu_usage_seconds_estimate": False,
                },
            },
        },
        {
            "seq": 5,
            "name": "lifecycle_observe",
            "t_mono": 1.6,
            "payload": {
                "tag": "post_acquire",
                "snapshot": {
                    "exists": True,
                    "state": "Running",
                    "passive": False,
                    "host_vm_alive": True,
                    "source": "kubernetes_fast_sandbox_cr_and_host",
                },
            },
        },
    ]
    seq = 6
    t = 2.0
    for cycle, completed_step in ((1, 4), (2, 8), (3, 12), (4, 15)):
        if cycle > 1:
            t_idle_start = t
            events.append(
                {
                    "seq": seq,
                    "name": "idle_begin",
                    "t_mono": t_idle_start,
                    "payload": {"after_cycle": cycle - 1},
                }
            )
            seq += 1
            pts = [
                ResourcePoint(
                    t_mono=t_idle_start + offset,
                    cpu_usage_seconds=1.0 + cycle * 0.1 + offset * 0.001,
                    memory_bytes=268435456.0,
                    source="opensandbox_fast_firecracker_cgroup_v2_ssh",
                    cgroup_identity="sandbox-fast-1:paradoxe-24:/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                )
                for offset in (0.0, 121.5, 243.0)
            ]
            summary = summarize_window(pts)
            events.append(
                {
                    "seq": seq,
                    "name": "lifecycle_observe",
                    "t_mono": t_idle_start + 5.0,
                    "payload": {
                        "tag": f"idle_after_cycle_{cycle - 1}",
                        "snapshot": {
                            "exists": True,
                            "state": "Running",
                            "passive": True,
                            "host_vm_alive": True,
                            "source": "kubernetes_fast_sandbox_cr_and_host",
                        },
                    },
                }
            )
            seq += 1
            t = t_idle_start + 243.0
            events.append(
                {
                    "seq": seq,
                    "name": "idle_end",
                    "t_mono": t,
                    "payload": {
                        "after_cycle": cycle - 1,
                        "measured_seconds": 243.0,
                        "raw_resource_samples": [p.to_dict() for p in pts],
                        "measurement_coverage": summary["measurement_coverage"],
                        "resource_integrals": summary,
                    },
                }
            )
            seq += 1
            events.append(
                {
                    "seq": seq,
                    "name": "verify",
                    "t_mono": t + 0.5,
                    "payload": {
                        "cycle": cycle - 1,
                        "phase": "post_idle",
                        "results": [{"assertion_id": "A_ok", "ok": True}],
                    },
                }
            )
            seq += 1
            for metric in (
                "post_idle_checkpoint_verification_latency",
                "post_idle_followup_total",
            ):
                events.append(
                    {
                        "seq": seq,
                        "name": metric,
                        "t_mono": t + 0.6,
                        "payload": {"cycle": cycle, "duration_s": 0.6},
                    }
                )
                seq += 1
            t += 1.0

        events.append(
            {
                "seq": seq,
                "name": "replay_submit",
                "t_mono": t + 0.5,
                "payload": {"cycle": cycle, "end": completed_step},
            }
        )
        seq += 1
        events.append(
            {
                "seq": seq,
                "name": "replay_terminal",
                "t_mono": t + 1.0,
                "payload": {
                    "cycle": cycle,
                    "status": "COMPLETED",
                    "raw": {
                        "status": "COMPLETED",
                        "exit_code": 0,
                        "completed_step": completed_step,
                    },
                },
            }
        )
        seq += 1
        if cycle > 1:
            events.append(
                {
                    "seq": seq,
                    "name": "post_idle_to_next_replay_completion",
                    "t_mono": t + 1.1,
                    "payload": {"cycle": cycle, "duration_s": 2.1},
                }
            )
            seq += 1
        events.append(
            {
                "seq": seq,
                "name": "verify",
                "t_mono": t + 1.5,
                "payload": {
                    "cycle": cycle,
                    "phase": "post_replay",
                    "results": [{"assertion_id": "A_ok", "ok": True}],
                },
            }
        )
        seq += 1
        t += 2.0

    reclaim: dict[str, Any] = {
        "logical_deleted": True,
        "physically_reclaimed": physically_reclaimed,
        "physical_boundary": "fast_firecracker_guest_process_or_cgroup",
    }
    if reclaim_reason:
        reclaim["unavailable_reason"] = reclaim_reason

    events.extend(
        [
            {"seq": seq, "name": "workload_success", "t_mono": t + 1.0, "payload": {}},
            {
                "seq": seq + 1,
                "name": "release",
                "t_mono": t + 2.0,
                "payload": {"reclaim": reclaim},
            },
            {"seq": seq + 2, "name": "run_success", "t_mono": t + 2.1, "payload": {}},
        ]
    )
    return events


class OpenSandboxFastAdapterTests(unittest.TestCase):
    def test_host_bash_scripts_pass_bash_syntax_check(self) -> None:
        scripts = [
            build_fast_host_discover_script(
                sandbox_id="fsb-test-1",
                cr_uid="uid-1",
                vm_id="vm-1",
                hint_pid="4242",
                hint_cgroup="/sys/fs/cgroup/fast-sandbox/fsb-test-1",
            ),
            build_fast_host_sample_script(
                sandbox_id="fsb-test-1",
                cr_uid="uid-1",
                pid="4242",
                starttime="12345",
                cgroup_path="/sys/fs/cgroup/fast-sandbox/fsb-test-1",
                dedicated_cgroup=True,
            ),
            build_fast_host_reclaim_script(
                sandbox_id="fsb-test-1",
                cr_uid="uid-1",
                pid="4242",
                starttime="12345",
                cgroup_path="/sys/fs/cgroup/fast-sandbox/fsb-test-1",
                dedicated_cgroup=True,
                vm_state_dir="/var/lib/fast-sandbox/firecracker/fsb-test-1",
            ),
        ]
        for script in scripts:
            self.assertNotIn("\nUID=", script)
            proc = subprocess.run(
                ["bash", "-n"],
                input=script.encode("utf-8"),
                capture_output=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace")
            )

    def test_env_domain_overrides_yaml_default_localhost(self) -> None:
        with patch.dict(
            os.environ,
            {
                "OPEN_SANDBOX_DOMAIN": "127.0.0.1:18080",
                "OPEN_SANDBOX_USE_SERVER_PROXY": "1",
            },
            clear=False,
        ):
            adapter = OpenSandboxFastAdapter(
                template_id="tpl-1",
                domain="localhost:8080",
                use_server_proxy=False,
                sdk=fake_sdk(),
            )
            explicit = OpenSandboxFastAdapter(
                template_id="tpl-1", domain="10.0.0.5:8080", sdk=fake_sdk()
            )
        self.assertEqual(adapter.domain, "127.0.0.1:18080")
        self.assertTrue(adapter.use_server_proxy)
        self.assertEqual(explicit.domain, "10.0.0.5:8080")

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
                return_value={"probe_status": "host_identity_captured"},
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
        self.assertEqual(
            FakeSandboxSync.created["metadata"],
            {
                "scenario": "scenario-a",
                "platform": "opensandbox-fast",
                "digest-label": "test",
            },
        )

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

    def test_capture_identities_discovers_host_firecracker_pid_and_cgroup(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
            },
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "sandboxes.sandbox.fast.io"):
                return subprocess.CompletedProcess(
                    args, 0, _fast_cr_json(host_ip=""), ""
                )
            if args[:2] == ("get", "node"):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    json.dumps(
                        {
                            "status": {
                                "addresses": [
                                    {"type": "InternalIP", "address": "172.16.100.24"}
                                ]
                            }
                        }
                    ),
                    "",
                )
            raise AssertionError(args)

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            self.assertEqual(node, "172.16.100.24")
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                "\n".join(
                    [
                        "fc_found=1",
                        "fc_pid=9123",
                        "fc_starttime=554433",
                        "fc_cgroup=/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                        "fc_dedicated_cgroup=1",
                        "fc_vm_state_dir=/var/lib/fast-sandbox/firecracker/sandbox-fast-1",
                        "fc_match_source=proc_cmdline",
                    ]
                )
                + "\n",
                "",
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]

        ids = adapter._capture_fast_host_reclaim_identities(handle)
        self.assertTrue(ids["host_observed_before_delete"])
        self.assertEqual(ids["probe_status"], "host_identity_captured")
        self.assertEqual(ids["node_ip"], "172.16.100.24")
        self.assertEqual(ids["firecracker_pid"], "9123")
        self.assertEqual(ids["firecracker_starttime"], "554433")
        self.assertTrue(ids["dedicated_cgroup"])
        self.assertEqual(
            ids["cgroup_path"], "/sys/fs/cgroup/fast-sandbox/sandbox-fast-1"
        )

    def test_capture_identities_scans_firecracker_nodes_when_cr_omits_node(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
            },
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "sandboxes.sandbox.fast.io"):
                return subprocess.CompletedProcess(
                    args, 0, _fast_cr_json(node_name="", host_ip=""), ""
                )
            if args[:2] == ("get", "nodes"):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    json.dumps(
                        {
                            "items": [
                                {
                                    "metadata": {"name": "paradoxe-23"},
                                    "status": {
                                        "addresses": [
                                            {"type": "InternalIP", "address": "172.16.100.23"}
                                        ]
                                    },
                                },
                                {
                                    "metadata": {"name": "paradoxe-24"},
                                    "status": {
                                        "addresses": [
                                            {"type": "InternalIP", "address": "172.16.100.24"}
                                        ]
                                    },
                                },
                            ]
                        }
                    ),
                    "",
                )
            raise AssertionError(args)

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            if node == "172.16.100.23":
                return subprocess.CompletedProcess(["ssh"], 0, "fc_found=0\n", "")
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                "fc_found=1\nfc_pid=8811\nfc_starttime=9900\nfc_dedicated_cgroup=0\n",
                "",
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]

        ids = adapter._capture_fast_host_reclaim_identities(handle)
        self.assertTrue(ids["host_observed_before_delete"])
        self.assertEqual(ids["node_name"], "paradoxe-24")
        self.assertEqual(ids["node_ip"], "172.16.100.24")
        self.assertEqual(ids["firecracker_pid"], "8811")
        self.assertFalse(ids["dedicated_cgroup"])

    def test_capture_identities_parses_assignment_annotation_and_32char_uid(
        self,
    ) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/fsb-real-1",
            meta={
                "sandbox_id": "fsb-real-1",
                "namespace": "opensandbox-dataplane",
            },
        )
        cr_uid = "74f084d0-a085-4aca-baa3-bd52eed64a8c"
        cr_json = json.dumps(
            {
                "metadata": {
                    "name": "fsb-real-1",
                    "uid": cr_uid,
                    "annotations": {
                        "sandbox.fast.io/assignment": json.dumps(
                            {
                                "fastletName": "firecracker-pool-fastlet-frwnj",
                                "nodeName": "paradoxe-58.rennes.grid5000.fr",
                                "runtimeInstanceID": "4ee4fbfb-0b8d",
                            }
                        )
                    },
                },
                "status": {
                    "placement": {"fastletName": "firecracker-pool-fastlet-frwnj"}
                },
            }
        )

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "sandboxes.sandbox.fast.io"):
                return subprocess.CompletedProcess(args, 0, cr_json, "")
            if args[:2] == ("get", "node"):
                return subprocess.CompletedProcess(
                    args,
                    0,
                    json.dumps(
                        {
                            "status": {
                                "addresses": [
                                    {"type": "InternalIP", "address": "172.16.101.58"}
                                ]
                            }
                        }
                    ),
                    "",
                )
            raise AssertionError(args)

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            self.assertEqual(node, "172.16.101.58")
            self.assertIn(cr_uid[:32], script)
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                "fc_found=1\nfc_pid=60809\nfc_starttime=359560\nfc_dedicated_cgroup=0\n"
                "fc_vm_state_dir=/var/lib/fast-sandbox/firecracker/jails/firecracker/74f084d0-a085-4aca-baa3-bd52eed6\n",
                "",
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]
        ids = adapter._capture_fast_host_reclaim_identities(handle)
        self.assertTrue(ids["host_observed_before_delete"])
        self.assertEqual(ids["node_name"], "paradoxe-58.rennes.grid5000.fr")
        self.assertEqual(ids["node_ip"], "172.16.101.58")
        self.assertEqual(ids["fastlet_pod"], "firecracker-pool-fastlet-frwnj")
        self.assertEqual(ids["firecracker_pid"], "60809")
        self.assertFalse(ids["dedicated_cgroup"])

    def test_pause_transport_keeps_lifecycle_passive_without_sdk_reconnect(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        fake = FakeSandbox()
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_name": "paradoxe-24",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "cgroup_path": "/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                    "dedicated_cgroup": True,
                    "host_observed_before_delete": True,
                    "probe_status": "host_identity_captured",
                },
            },
        )
        adapter.pause_transport()
        self.assertTrue(fake.closed)
        self.assertTrue(adapter._transport_paused)

        def fake_kubectl(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "sandboxes.sandbox.fast.io"):
                return subprocess.CompletedProcess(args, 0, _fast_cr_json(), "")
            raise AssertionError(args)

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                "probe_ok=1\nprocess_present=1\nmatched_pid=9123\ncgroup_present=1\nvm_state_dir_present=1\n",
                "",
            )

        adapter._kubectl = fake_kubectl  # type: ignore[method-assign]
        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]

        life = adapter.observe_lifecycle(handle)
        self.assertTrue(life["passive"])
        self.assertTrue(life["exists"])
        self.assertEqual(life["state"], "Running")
        self.assertTrue(life["host_vm_alive"])
        self.assertTrue(life["host_process_present"])
        self.assertTrue(life["host_cgroup_present"])
        self.assertEqual(life["source"], "kubernetes_fast_sandbox_cr_and_host")
        self.assertEqual(FakeSandboxSync.connect_calls, 0)
        self.assertEqual(fake.get_info_calls, 0)

        with self.assertRaisesRegex(RuntimeError, "opensandbox_transport_paused"):
            adapter._current_sandbox(handle)

        with patch.object(adapter, "health", return_value={"status": "UP"}):
            resumed = adapter.ensure_transport(handle)
        self.assertFalse(adapter._transport_paused)
        self.assertEqual(FakeSandboxSync.connect_calls, 1)
        self.assertIn("proxy_establish_s", resumed)

    def test_passive_lifecycle_handles_notfound_and_kubectl_unavailable(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
            },
        )

        def fake_notfound(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                args,
                1,
                "",
                'Error from server (NotFound): sandboxes.sandbox.fast.io "sandbox-fast-1" not found',
            )

        adapter._kubectl = fake_notfound  # type: ignore[method-assign]
        nf = adapter.observe_lifecycle(handle)
        self.assertFalse(nf["exists"])
        self.assertEqual(nf["state"], "NotFound")
        self.assertTrue(nf["passive"])

        def boom(*_a: object, **_k: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("kubectl")

        adapter._kubectl = boom  # type: ignore[method-assign]
        err = adapter.observe_lifecycle(handle)
        self.assertIsNone(err["exists"])
        self.assertIsNone(err["state"])
        self.assertIn("kubectl_unavailable", str(err["unavailable_reason"]))
        self.assertEqual(FakeSandboxSync.connect_calls, 0)

    def test_sample_resources_prefers_dedicated_cgroup_while_paused(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_name": "paradoxe-24",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "cgroup_path": "/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                    "dedicated_cgroup": True,
                    "host_observed_before_delete": True,
                },
            },
        )

        outputs = [
            "sample_mode=cgroup_v2\ncgroup_path=/sys/fs/cgroup/fast-sandbox/sandbox-fast-1\nusage_usec=1500000\nmemory_current=268435456\n",
            "sample_mode=cgroup_v2\ncgroup_path=/sys/fs/cgroup/fast-sandbox/sandbox-fast-1\nusage_usec=1750000\nmemory_current=268435456\n",
        ]

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            self.assertEqual(node, "172.16.100.24")
            return subprocess.CompletedProcess(["ssh"], 0, outputs.pop(0), "")

        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]

        s1 = adapter.sample_resources(handle)
        s2 = adapter.sample_resources(handle)

        self.assertEqual(s1["cpu_usage_seconds"], 1.5)
        self.assertEqual(s2["cpu_usage_seconds"], 1.75)
        self.assertEqual(s1["memory_bytes"], 268435456.0)
        self.assertEqual(s1["source"], "opensandbox_fast_firecracker_cgroup_v2_ssh")
        self.assertEqual(
            s1["accounting_boundary"], "opensandbox_fast_host_firecracker_cgroup"
        )
        self.assertFalse(s1["cpu_usage_seconds_estimate"])
        self.assertEqual(FakeSandboxSync.connect_calls, 0)

        win = summarize_window(
            [
                ResourcePoint(
                    t_mono=0.0,
                    cpu_usage_seconds=s1["cpu_usage_seconds"],
                    memory_bytes=s1["memory_bytes"],
                    source=s1["source"],
                    cgroup_identity=s1["cgroup_identity"],
                ),
                ResourcePoint(
                    t_mono=10.0,
                    cpu_usage_seconds=s2["cpu_usage_seconds"],
                    memory_bytes=s2["memory_bytes"],
                    source=s2["source"],
                    cgroup_identity=s2["cgroup_identity"],
                ),
            ]
        )
        self.assertAlmostEqual(win["cpu_seconds"], 0.25)
        self.assertAlmostEqual(win["memory_gib_seconds"], 2.5)
        self.assertTrue(win["integrals_valid"])

    def test_sample_resources_uses_proc_stat_when_no_dedicated_cgroup(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_name": "paradoxe-24",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "dedicated_cgroup": False,
                    "host_observed_before_delete": True,
                },
            },
        )

        def fake_ssh(node: str, script: str) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                ["ssh"],
                0,
                "\n".join(
                    [
                        "sample_mode=proc_stat",
                        "fc_process_running=1",
                        "fc_pid=9123",
                        "fc_starttime=554433",
                        "utime_ticks=250",
                        "stime_ticks=50",
                        "clk_tck=100",
                        "vm_rss_kb=524288",
                        "smaps_pss_kb=400000",
                    ]
                )
                + "\n",
                "",
            )

        adapter._ssh_bash = fake_ssh  # type: ignore[method-assign]
        sample = adapter.sample_resources(handle)

        self.assertEqual(sample["cpu_usage_seconds"], 3.0)
        self.assertEqual(sample["memory_bytes"], 524288 * 1024.0)
        self.assertEqual(sample["pss_bytes"], 400000 * 1024.0)
        self.assertEqual(sample["source"], "opensandbox_fast_firecracker_proc_ssh")
        self.assertEqual(
            sample["accounting_boundary"], "opensandbox_fast_host_firecracker_process"
        )
        self.assertFalse(sample["cpu_usage_seconds_estimate"])
        self.assertEqual(
            sample["cgroup_identity"], "sandbox-fast-1:paradoxe-24:pid:9123:554433"
        )
        self.assertEqual(FakeSandboxSync.connect_calls, 0)

    def test_sample_resources_refuses_sdk_when_paused_and_host_fails(self) -> None:
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=fake_sdk())
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "node_ip": "172.16.100.24",
                    "host_observed_before_delete": True,
                },
            },
        )
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"], 255, "", "Permission denied"
        )

        sample = adapter.sample_resources(handle)
        self.assertNotIn("cpu_usage_seconds", sample)
        self.assertEqual(sample["source"], "opensandbox_fast_passive_idle")
        self.assertEqual(sample["unavailable_reason"], "fast_host_sample_ssh_failed")
        self.assertEqual(FakeSandboxSync.connect_calls, 0)

    def test_sample_resources_falls_back_to_labeled_sdk_only_when_transport_up(
        self,
    ) -> None:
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
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "node_ip": "172.16.100.24",
                    "host_observed_before_delete": True,
                },
            },
        )
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"], 255, "", "ssh unreachable"
        )

        sample = adapter.sample_resources(handle)
        self.assertEqual(fake.get_metrics_calls, 1)
        self.assertTrue(sample["cpu_usage_seconds_estimate"])
        self.assertEqual(sample["accounting_boundary"], "opensandbox_sdk_guest_metrics")
        self.assertEqual(
            sample["host_probe_unavailable_reason"], "fast_host_sample_ssh_failed"
        )

    def test_release_cr_notfound_without_host_observation_stays_none_not_reclaimed(
        self,
    ) -> None:
        """CR deletion alone must NEVER be labeled as physical reclaim."""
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
        self.assertEqual(
            result["unavailable_reason"],
            "fast_host_node_missing_for_reclaim_probe",
        )
        self.assertEqual(
            result["physical_boundary"],
            "fast_firecracker_guest_process_or_cgroup",
        )

    def test_release_cr_notfound_with_node_but_no_predelete_host_observation_is_none(
        self,
    ) -> None:
        """If VM was never seen on host pre-delete, absence grep must stay None."""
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
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_name": "paradoxe-24",
                    "node_ip": "172.16.100.24",
                    "host_observed_before_delete": False,
                    "probe_status": "cr_uid_captured_host_identity_missing",
                },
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
        with patch.object(
            adapter,
            "_capture_fast_host_reclaim_identities",
            return_value=handle.meta["fast_host_reclaim_identities"],
        ):
            result = adapter.release_with_reclaim(handle)

        self.assertTrue(result["logical_deleted"])
        self.assertIsNone(result["physically_reclaimed"])
        self.assertEqual(
            result["unavailable_reason"],
            "fast_host_identity_not_observed_before_delete",
        )

    def test_release_proves_physical_reclaim_when_process_and_cgroup_absent(
        self,
    ) -> None:
        fake = FakeSandbox()
        clock = FakeClock()
        adapter = OpenSandboxFastAdapter(
            template_id="tpl-1",
            sdk=fake_sdk(),
            clock=clock,
            sleeper=clock.sleep,
        )
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_name": "paradoxe-24",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "cgroup_path": "/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                    "dedicated_cgroup": True,
                    "vm_state_dir": "/var/lib/fast-sandbox/firecracker/sandbox-fast-1",
                    "host_observed_before_delete": True,
                    "probe_status": "host_identity_captured",
                },
            },
        )

        adapter._kubectl = lambda *a, **k: subprocess.CompletedProcess(  # type: ignore[method-assign]
            a, 1, "", 'Error from server (NotFound): sandboxes "sandbox-fast-1" not found'
        )
        ssh_outputs = [
            "probe_ok=1\nprocess_present=1\nmatched_pid=9123\ncgroup_present=1\nvm_state_dir_present=1\n",
            "probe_ok=1\nprocess_present=0\nmatched_pid=\ncgroup_present=0\nvm_state_dir_present=0\n",
        ]
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"], 0, ssh_outputs.pop(0), ""
        )

        result = adapter.release_with_reclaim(handle)
        self.assertTrue(fake.destroyed)
        self.assertTrue(result["logical_deleted"])
        self.assertTrue(result["physically_reclaimed"])
        self.assertFalse(result["process_present"])
        self.assertFalse(result["cgroup_present"])
        self.assertNotIn("unavailable_reason", result)

    def test_release_marks_false_when_firecracker_process_or_cgroup_persists(
        self,
    ) -> None:
        fake = FakeSandbox()
        clock = FakeClock()
        adapter = OpenSandboxFastAdapter(
            template_id="tpl-1",
            reclaim_timeout_s=2.0,
            sdk=fake_sdk(),
            clock=clock,
            sleeper=clock.sleep,
        )
        adapter._sandbox = fake
        adapter._transport_up = True
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "cr_uid": "cr-uid-fast-1",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "cgroup_path": "/sys/fs/cgroup/fast-sandbox/sandbox-fast-1",
                    "dedicated_cgroup": True,
                    "host_observed_before_delete": True,
                },
            },
        )
        adapter._kubectl = lambda *a, **k: subprocess.CompletedProcess(  # type: ignore[method-assign]
            a, 1, "", 'Error from server (NotFound): sandboxes "sandbox-fast-1" not found'
        )
        # Process exited, but dedicated cgroup still exists -> FAIL (False).
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"],
            0,
            "probe_ok=1\nprocess_present=0\nmatched_pid=\ncgroup_present=1\nvm_state_dir_present=na\n",
            "",
        )

        result = adapter.release_with_reclaim(handle)
        self.assertTrue(result["logical_deleted"])
        self.assertFalse(result["physically_reclaimed"])
        self.assertTrue(result["cgroup_present"])
        self.assertEqual(
            result["unavailable_reason"], "fast_host_firecracker_still_present"
        )

    def test_release_marks_none_on_host_ssh_failure(self) -> None:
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
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "dedicated_cgroup": False,
                    "host_observed_before_delete": True,
                },
            },
        )
        adapter._kubectl = lambda *a, **k: subprocess.CompletedProcess(  # type: ignore[method-assign]
            a, 1, "", 'Error from server (NotFound): sandboxes "sandbox-fast-1" not found'
        )
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"], 255, "", "ssh: connect to host timed out"
        )

        result = adapter.release_with_reclaim(handle)
        self.assertTrue(result["logical_deleted"])
        self.assertIsNone(result["physically_reclaimed"])
        self.assertEqual(result["unavailable_reason"], "ssh_or_host_probe_failure")

    def test_release_succeeds_even_if_called_while_transport_paused(self) -> None:
        reconnected = FakeSandbox()
        sdk = fake_sdk()
        FakeSandboxSync.connect_sandbox = reconnected
        adapter = OpenSandboxFastAdapter(template_id="tpl-1", sdk=sdk)
        adapter._transport_paused = True
        adapter._sandbox = None
        handle = LogicalHandle(
            platform="opensandbox_fast",
            identity="opensandbox-dataplane/sandbox-fast-1",
            meta={
                "sandbox_id": "sandbox-fast-1",
                "namespace": "opensandbox-dataplane",
                "fast_host_reclaim_identities": {
                    "sandbox_id": "sandbox-fast-1",
                    "node_ip": "172.16.100.24",
                    "firecracker_pid": "9123",
                    "firecracker_starttime": "554433",
                    "dedicated_cgroup": False,
                    "host_observed_before_delete": True,
                },
            },
        )
        adapter._kubectl = lambda *a, **k: subprocess.CompletedProcess(  # type: ignore[method-assign]
            a, 1, "", 'Error from server (NotFound): sandboxes "sandbox-fast-1" not found'
        )
        adapter._ssh_bash = lambda *_a: subprocess.CompletedProcess(  # type: ignore[method-assign]
            ["ssh"],
            0,
            "probe_ok=1\nprocess_present=0\nmatched_pid=\ncgroup_present=na\nvm_state_dir_present=na\n",
            "",
        )

        result = adapter.release_with_reclaim(handle)
        self.assertTrue(reconnected.destroyed)
        self.assertTrue(result["logical_deleted"])
        self.assertTrue(result["physically_reclaimed"])

    def test_acceptance_and_bare_metal_stratum_gate_remain_strict(self) -> None:
        res_pass = evaluate_events(_fast_idle_events(physically_reclaimed=True), mode="idle")
        self.assertEqual(res_pass.verdict, "PASS", res_pass.reasons)

        res_blocked = evaluate_events(
            _fast_idle_events(
                physically_reclaimed=None,
                reclaim_reason="fast_host_identity_not_observed_before_delete",
            ),
            mode="idle",
        )
        self.assertEqual(res_blocked.verdict, "BLOCKED")
        self.assertIn("physical_reclaim_evidence_unavailable", res_blocked.reasons)

        res_fail = evaluate_events(
            _fast_idle_events(
                physically_reclaimed=False,
                reclaim_reason="fast_host_firecracker_still_present",
            ),
            mode="idle",
        )
        self.assertEqual(res_fail.verdict, "FAIL")
        self.assertIn("physical_reclamation_failed", res_fail.reasons)

        # Bare-metal stratum gate accepts opensandbox_fast only as a separate stratum.
        self.assertEqual(BARE_METAL_STRATUM_PLATFORMS, ("opensandbox_fast",))
        matrix_report = {
            "gate_pass": True,
            "runs": [
                {
                    "run_dir": "out/opensandbox_fast_reference_s1",
                    "exit_code": 0,
                    "acceptance": {"verdict": "PASS"},
                },
                {
                    "run_dir": "out/opensandbox_fast_idle_s1",
                    "exit_code": 0,
                    "acceptance": {"verdict": "PASS"},
                },
            ]
        }
        doc = build_stratum_gate_document(
            stratum="bare_metal",
            matrix_report=matrix_report,
            matrix_meta={"git_sha": "abc123"},
            git_sha="abc123",
            image="ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724",
            config_path="benchmark/configs/scenario_a_ghcr_status_api.yaml",
            config_digest="ed498424",
            modes=["reference", "idle"],
            environment={
                "hostname": "paradoxe-23",
                "kubeconfig": "/etc/kubernetes/admin.conf",
                "stratum_host_class": "bare_metal",
            },
            trace_sha256="67e2693c",
            idle_duration_s=243,
        )
        self.assertTrue(doc["gate_pass"])
        self.assertFalse(doc["full_campaign_gate"])
        with tempfile.TemporaryDirectory() as tmp:
            gate_path = Path(tmp) / "bare_metal_stratum_gate.json"
            gate_path.write_text(json.dumps(doc))
            check = verify_stratum_gate(
                gate_path,
                stratum="bare_metal",
                git_sha="abc123",
                image="ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724",
                config_path="benchmark/configs/scenario_a_ghcr_status_api.yaml",
                config_digest="ed498424",
                modes=["reference", "idle"],
                environment={
                    "hostname": "paradoxe-23",
                    "kubeconfig": "/etc/kubernetes/admin.conf",
                    "stratum_host_class": "bare_metal",
                },
                trace_sha256="67e2693c",
                idle_duration_s=243,
            )
        self.assertTrue(check.ok, check.reasons)


if __name__ == "__main__":
    unittest.main()
