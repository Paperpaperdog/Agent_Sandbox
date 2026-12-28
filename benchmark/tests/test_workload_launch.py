"""Regression tests for status-API launch command resolution and reclaim NotFound."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping
from unittest.mock import patch

from benchmark.adapters.agent_sandbox import AgentSandboxAdapter
from benchmark.adapters.native_pod import NativePodAdapter
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.adapters.workload_launch import (
    GHCR_STATUS_API_DIGEST,
    GHCR_STATUS_API_IMAGE,
    HISTORICAL_REPLAY_COMMAND,
    STATUS_API_SHIM_COMMAND,
    kubectl_not_found,
    resolve_container_command,
    resolve_cpu_memory,
)


class ResolveLaunchTests(unittest.TestCase):
    def test_historical_default(self) -> None:
        cmd = resolve_container_command(
            {"image": "registry.example/sweperf@sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"}
        )
        self.assertEqual(cmd, HISTORICAL_REPLAY_COMMAND)

    def test_status_api_digest_selects_shim(self) -> None:
        from benchmark.adapters.workload_launch import GHCR_STATUS_API_FAST_NC_IMAGE

        cmd = resolve_container_command({"image": GHCR_STATUS_API_IMAGE})
        self.assertEqual(cmd, STATUS_API_SHIM_COMMAND)
        cmd_nc = resolve_container_command({"image": GHCR_STATUS_API_FAST_NC_IMAGE})
        self.assertEqual(cmd_nc, STATUS_API_SHIM_COMMAND)

    def test_explicit_command_wins(self) -> None:
        cmd = resolve_container_command(
            {
                "image": GHCR_STATUS_API_IMAGE,
                "container_command": ["python3", "/custom.py"],
            }
        )
        self.assertEqual(cmd, ["python3", "/custom.py"])

    def test_nested_resources_cpu_memory(self) -> None:
        cpu, memory = resolve_cpu_memory({"resources": {"cpu": "2", "memory": "4Gi"}})
        self.assertEqual((cpu, memory), ("2", "4Gi"))

    def test_kubectl_not_found_distinguishes_transport_errors(self) -> None:
        not_found = subprocess.CompletedProcess(
            args=["kubectl"], returncode=1, stdout="", stderr='Error from server (NotFound): pods "x" not found'
        )
        transport = subprocess.CompletedProcess(
            args=["kubectl"], returncode=1, stdout="", stderr="Unable to connect to the server"
        )
        self.assertTrue(kubectl_not_found(not_found))
        self.assertFalse(kubectl_not_found(transport))


class NativePodLaunchTests(unittest.TestCase):
    def test_acquire_uses_shim_for_status_api_image(self) -> None:
        adapter = NativePodAdapter(kubeconfig="/tmp/fake.kube")
        applied: Dict[str, Any] = {}

        def fake_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if cmd[:1] == ["bash"]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "apply" in cmd:
                applied["pod"] = json.loads(kwargs.get("input") or "{}")
                return subprocess.CompletedProcess(cmd, 0, "created", "")
            joined = " ".join(cmd)
            if "jsonpath={.status.phase}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "Running", "")
            if "jsonpath={.metadata.uid}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "uid-1", "")
            if "jsonpath={.spec.nodeName}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "node-1", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with (
            patch("benchmark.adapters.native_pod.subprocess.run", side_effect=fake_run),
            patch.object(adapter, "_start_port_forward", return_value={"proxy_establish_s": 0.1}),
            patch("benchmark.adapters.native_pod.health", return_value={"status": "UP"}),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": GHCR_STATUS_API_IMAGE,
                    "pod_name": "sweperf-test",
                    "resources": {"cpu": "2", "memory": "4Gi"},
                    "digest_label": "ghcr_public_rebuilt_status_api_v1",
                }
            )
        command = applied["pod"]["spec"]["containers"][0]["command"]
        self.assertEqual(command, STATUS_API_SHIM_COMMAND)
        self.assertEqual(handle.meta["effective_container_command"], STATUS_API_SHIM_COMMAND)
        self.assertEqual(handle.meta["resource_limits"]["cpu"], "2")
        self.assertIn(GHCR_STATUS_API_DIGEST, handle.meta["image"])
        self.assertEqual(
            applied["pod"]["spec"]["nodeSelector"]["kubernetes.io/hostname"],
            "node-1",
        )

    def test_acquire_preserves_historical_replay_command(self) -> None:
        adapter = NativePodAdapter(kubeconfig="/tmp/fake.kube")
        applied: Dict[str, Any] = {}

        def fake_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if cmd[:1] == ["bash"]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "apply" in cmd:
                applied["pod"] = json.loads(kwargs.get("input") or "{}")
                return subprocess.CompletedProcess(cmd, 0, "created", "")
            joined = " ".join(cmd)
            if "jsonpath={.status.phase}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "Running", "")
            if "jsonpath={.metadata.uid}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "uid-1", "")
            if "jsonpath={.spec.nodeName}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "node-1", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with (
            patch("benchmark.adapters.native_pod.subprocess.run", side_effect=fake_run),
            patch.object(adapter, "_start_port_forward", return_value={}),
            patch("benchmark.adapters.native_pod.health", return_value={"status": "UP"}),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            adapter.acquire(
                {
                    "image": (
                        "10.158.4.1:5000/scenario-a/sweperf-django-11099@"
                        "sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"
                    ),
                    "pod_name": "sweperf-hist",
                }
            )
        self.assertEqual(
            applied["pod"]["spec"]["containers"][0]["command"],
            HISTORICAL_REPLAY_COMMAND,
        )

    def test_reclaim_does_not_treat_transport_error_as_deleted(self) -> None:
        adapter = NativePodAdapter(reclaim_timeout_s=0.01)
        adapter._clock = lambda: 0.0  # type: ignore[method-assign]
        # Force deadline immediately after first loop by advancing clock.
        ticks = {"n": 0}

        def clock() -> float:
            ticks["n"] += 1
            return 0.0 if ticks["n"] < 3 else 10.0

        adapter._clock = clock  # type: ignore[method-assign]
        handle_meta = {
            "namespace": "scenario-a",
            "pod": "p1",
            "pod_uid": "uid-1",
            "node_name": "node-1",
        }
        from benchmark.adapters.base import LogicalHandle

        handle = LogicalHandle(platform="native_pod", identity="scenario-a/p1", meta=handle_meta)

        def fake_kubectl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(
                args, 1, "", "Unable to connect to the server: dial tcp timeout"
            )

        with (
            patch.object(adapter, "_stop_port_forward"),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
        ):
            result = adapter.release_with_reclaim(handle)
        self.assertFalse(result["logical_deleted"])
        self.assertEqual(result.get("unavailable_reason"), "get_api_or_transport_failure")

    def test_reclaim_ssh_failure_is_unknown_not_success(self) -> None:
        adapter = NativePodAdapter(reclaim_timeout_s=30.0)
        # Monotonic enough to enter the wait loop once, then expire.
        times = iter([0.0, 0.0, 0.0, 100.0])
        adapter._clock = lambda: next(times)  # type: ignore[method-assign]
        from benchmark.adapters.base import LogicalHandle

        handle = LogicalHandle(
            platform="native_pod",
            identity="scenario-a/p1",
            meta={
                "namespace": "scenario-a",
                "pod": "p1",
                "pod_uid": "uid-1",
                "node_name": "node-1",
            },
        )

        def fake_kubectl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(
                args, 1, "", 'Error from server (NotFound): pods "p1" not found'
            )

        with (
            patch.object(adapter, "_stop_port_forward"),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch("benchmark.adapters.native_pod.time.sleep"),
            patch(
                "benchmark.adapters.native_pod.probe_pod_cgroup_reclaim",
                return_value={
                    "physically_reclaimed": None,
                    "cgroup_present": None,
                    "unavailable_reason": "ssh_or_probe_failure",
                },
            ) as probe,
        ):
            result = adapter.release_with_reclaim(handle)
        probe.assert_called_once_with("node-1", "uid-1", ssh_user="root")
        self.assertTrue(result["logical_deleted"])
        self.assertIsNone(result["physically_reclaimed"])
        self.assertEqual(result["unavailable_reason"], "ssh_or_probe_failure")

    def test_prepare_moves_namespace_and_version_outside_acquire_and_skips_double_health(
        self,
    ) -> None:
        from benchmark.adapters.base import POLL_MAX_S

        adapter = NativePodAdapter(kubeconfig="/tmp/fake.kube")
        kubectl_calls: List[List[str]] = []
        sleeps: List[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]
        phase_polls = iter(["Pending", "Pending", "Running"])

        def fake_run(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            kubectl_calls.append(cmd)
            if cmd[:1] == ["bash"]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "version" in cmd:
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    json.dumps(
                        {
                            "serverVersion": {"gitVersion": "v1.36.0"},
                            "clientVersion": {"gitVersion": "v1.36.0"},
                        }
                    ),
                    "",
                )
            if "apply" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "created", "")
            joined = " ".join(cmd)
            if "jsonpath={.status.phase}" in joined:
                return subprocess.CompletedProcess(cmd, 0, next(phase_polls), "")
            if "jsonpath={.metadata.uid}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "uid-1", "")
            if "jsonpath={.spec.nodeName}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "node-1", "")
            if "jsonpath={.status.hostIP}" in joined:
                return subprocess.CompletedProcess(cmd, 0, "10.0.0.1", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with (
            patch("benchmark.adapters.native_pod.subprocess.run", side_effect=fake_run),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            prep = adapter.prepare({"namespace": "scenario-a"})

        self.assertEqual(prep["expected_node"], "node-1")
        self.assertEqual(prep["platform_versions"]["kubernetes_server"], "v1.36.0")
        kubectl_calls.clear()

        with (
            patch("benchmark.adapters.native_pod.subprocess.run", side_effect=fake_run),
            patch.object(
                adapter,
                "_start_port_forward",
                return_value={
                    "proxy_establish_s": 0.05,
                    "health_s": 0.02,
                    "health_payload": {"status": "UP"},
                },
            ),
            patch(
                "benchmark.adapters.native_pod.health",
                side_effect=AssertionError("redundant second /health call"),
            ),
        ):
            handle = adapter.acquire(
                {
                    "image": GHCR_STATUS_API_IMAGE,
                    "pod_name": "sweperf-prep",
                    "namespace": "scenario-a",
                }
            )

        self.assertFalse(any("create" in c and "namespace" in c for c in kubectl_calls))
        self.assertFalse(any("version" in c for c in kubectl_calls))
        self.assertTrue(sleeps)
        self.assertTrue(all(0.0 < s <= POLL_MAX_S for s in sleeps), sleeps)
        self.assertEqual(handle.meta["node_ip"], "10.0.0.1")
        self.assertEqual(handle.meta["health"], {"status": "UP"})
        self.assertNotIn("health_payload", handle.meta["acquire_transport_timing"])

    def test_probe_first_command_exec_fallback_and_reclaim_distinct_timestamps(self) -> None:
        from benchmark.adapters.base import LogicalHandle, POLL_MAX_S

        adapter = NativePodAdapter(kubeconfig="/tmp/fake.kube", reclaim_timeout_s=10.0)
        sleeps: List[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]
        ticks = iter([10.0, 10.1, 10.2, 10.35, 10.6, 10.9, 11.2])
        adapter._clock = lambda: next(ticks)  # type: ignore[method-assign]

        handle = LogicalHandle(
            platform="native_pod",
            identity="scenario-a/p1",
            meta={
                "namespace": "scenario-a",
                "pod": "p1",
                "pod_uid": "uid-1",
                "node_name": "node-1",
                "node_ip": "10.158.0.2",
                "base_url": "http://127.0.0.1:18080",
            },
        )
        with (
            patch(
                "benchmark.adapters.native_pod.urlopen",
                side_effect=OSError("connection refused"),
            ),
            patch.object(
                adapter,
                "_kubectl",
                return_value=subprocess.CompletedProcess(["kubectl"], 0, "nonce-42", ""),
            ),
        ):
            probe_ok = adapter.probe_first_command(handle, "nonce-42")
        self.assertTrue(probe_ok["ok"])
        self.assertEqual(probe_ok["stdout"], "nonce-42")
        self.assertEqual(probe_ok["transport"], "kubectl_exec")

        get_responses = iter(
            [
                subprocess.CompletedProcess(["kubectl"], 0, "p1", ""),
                subprocess.CompletedProcess(
                    ["kubectl"], 1, "", 'Error from server (NotFound): pods "p1" not found'
                ),
            ]
        )

        def fake_kubectl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
            if args and args[0] == "delete":
                return subprocess.CompletedProcess(args, 0, "", "")
            return next(get_responses)

        with (
            patch.object(adapter, "_stop_port_forward"),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch(
                "benchmark.adapters.native_pod.probe_pod_cgroup_reclaim",
                return_value={"physically_reclaimed": True, "cgroup_present": False},
            ) as cgroup_probe,
        ):
            rel = adapter.release_with_reclaim(handle)

        cgroup_probe.assert_called_once_with("10.158.0.2", "uid-1", ssh_user="root")
        self.assertTrue(rel["logical_deleted"])
        self.assertTrue(rel["physically_reclaimed"])
        self.assertIn("logical_deleted_t_mono_ns", rel)
        self.assertIn("reclaim_confirmed_t_mono_ns", rel)
        self.assertGreater(
            rel["reclaim_confirmed_t_mono_ns"], rel["logical_deleted_t_mono_ns"]
        )
        self.assertTrue(sleeps and all(s <= POLL_MAX_S for s in sleeps), sleeps)


class SubstrateTemplateTests(unittest.TestCase):
    def test_template_uses_shim_and_refreshes_on_command_change(self) -> None:
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        created: Dict[str, Any] = {}
        deleted: List[str] = []

        def fake_ate(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "actor-template"):
                payload = {
                    "containers": [
                        {
                            "image": GHCR_STATUS_API_IMAGE,
                            "command": HISTORICAL_REPLAY_COMMAND,
                        }
                    ]
                }
                return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")
            if args[:2] == ("delete", "actor-template"):
                deleted.append(args[2])
                return subprocess.CompletedProcess(args, 0, "", "")
            if args[:2] == ("create", "actor-template"):
                path = args[args.index("-f") + 1]
                created["yaml"] = Path(path).read_text(encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, "", "")
            if args[:2] == ("create", "atespace"):
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if "workerImage" in " ".join(args):
                return subprocess.CompletedProcess(args, 0, "ateworker:test", "")
            if "readyReplicas" in " ".join(args):
                return subprocess.CompletedProcess(args, 0, "1", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        with (
            patch.object(adapter, "_ate", side_effect=fake_ate),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch.object(adapter, "_kubectl_apply"),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            adapter._ensure_pool_and_template(
                GHCR_STATUS_API_IMAGE, STATUS_API_SHIM_COMMAND, cpu="2", memory="4Gi"
            )
        self.assertEqual(deleted, ["sweperf-django-11099"])
        self.assertIn("/status_api_shim.py", created["yaml"])
        self.assertNotIn("/replay.py", created["yaml"])

    def test_workerpool_manifest_pins_node_selector_on_template(self) -> None:
        """ate.dev/v1 WorkerPool: nodeSelector on template, never template.spec."""
        adapter = SubstrateAdapter(kubeconfig="/tmp/fake.kube")
        applied: Dict[str, Any] = {}

        def fake_ate(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "actor-template"):
                return subprocess.CompletedProcess(args, 1, "", "not found")
            if args[:2] == ("create", "actor-template"):
                return subprocess.CompletedProcess(args, 0, "", "")
            if args[:2] == ("create", "atespace"):
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if "workerImage" in " ".join(args):
                return subprocess.CompletedProcess(args, 0, "ateworker:test", "")
            if "readyReplicas" in " ".join(args):
                return subprocess.CompletedProcess(args, 0, "1", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        def capture_apply(obj: Mapping[str, Any]) -> None:
            applied["manifest"] = obj

        with (
            patch.object(adapter, "_ate", side_effect=fake_ate),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch.object(adapter, "_kubectl_apply", side_effect=capture_apply),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="virtual-158-28-2",
            ),
        ):
            adapter._ensure_pool_and_template(
                GHCR_STATUS_API_IMAGE, STATUS_API_SHIM_COMMAND, cpu="2", memory="4Gi"
            )

        manifest = applied["manifest"]
        self.assertEqual(manifest["kind"], "WorkerPool")
        self.assertEqual(manifest["apiVersion"], "ate.dev/v1")
        template = manifest["spec"]["template"]
        self.assertNotIn("spec", template)
        self.assertEqual(
            template["nodeSelector"],
            {"kubernetes.io/hostname": "virtual-158-28-2"},
        )
        self.assertEqual(template["resources"]["requests"]["cpu"], "2")
        self.assertEqual(template["resources"]["requests"]["memory"], "4Gi")
        self.assertEqual(adapter._expected_workload_node, "virtual-158-28-2")

    def test_configurable_worker_image_and_custom_resources_in_template(self) -> None:
        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube",
            worker_image="ghcr.io/example/ateworker:v1.1.0",
        )
        created: Dict[str, Any] = {}
        applied: Dict[str, Any] = {}
        kubectl_calls: List[tuple[str, ...]] = []

        def fake_ate(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            if args[:2] == ("get", "actor-template"):
                return subprocess.CompletedProcess(args, 1, "", "not found")
            if args[:2] == ("create", "actor-template"):
                path = args[args.index("-f") + 1]
                created["yaml"] = Path(path).read_text(encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        def fake_kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
            kubectl_calls.append(args)
            if "readyReplicas" in " ".join(args):
                return subprocess.CompletedProcess(args, 0, "1", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        with (
            patch.object(adapter, "_ate", side_effect=fake_ate),
            patch.object(adapter, "_kubectl", side_effect=fake_kubectl),
            patch.object(
                adapter, "_kubectl_apply", side_effect=lambda obj: applied.update(obj)
            ),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="node-1",
            ),
        ):
            adapter._ensure_pool_and_template(
                GHCR_STATUS_API_IMAGE,
                STATUS_API_SHIM_COMMAND,
                cpu="4",
                memory="8Gi",
            )

        self.assertFalse(
            any("ate-demo-counter" in " ".join(c) for c in kubectl_calls),
            kubectl_calls,
        )
        self.assertEqual(
            applied["spec"]["workerImage"],
            "ghcr.io/example/ateworker:v1.1.0",
        )
        self.assertEqual(applied["spec"]["template"]["resources"]["requests"]["cpu"], "4")
        self.assertEqual(applied["spec"]["template"]["resources"]["limits"]["cpu"], "5")
        self.assertEqual(applied["spec"]["template"]["resources"]["limits"]["memory"], "10Gi")
        self.assertIn("cpuMillicores: 4000", created["yaml"])
        self.assertIn("memoryBytes: 8589934592", created["yaml"])

    def test_prepare_skips_setup_in_acquire_and_no_2s_sleeps(self) -> None:
        from benchmark.adapters.base import POLL_MAX_S

        adapter = SubstrateAdapter(
            kubeconfig="/tmp/fake.kube",
            worker_image="ghcr.io/example/ateworker:v1.1.0",
        )
        sleeps: List[float] = []
        adapter._sleeper = sleeps.append  # type: ignore[method-assign]

        with (
            patch.object(adapter, "_require_tools"),
            patch.object(adapter, "_ensure_pool_and_template") as ensure_pool,
            patch.object(
                adapter,
                "platform_versions",
                return_value={"adapter": "substrate", "ate_version": "v1.1.0"},
            ) as versions_fn,
        ):
            adapter._expected_workload_node = "node-1"
            prep = adapter.prepare(
                {
                    "image": GHCR_STATUS_API_IMAGE,
                    "resources": {"cpu": "2", "memory": "4Gi"},
                }
            )
        self.assertEqual(prep["platform_versions"]["ate_version"], "v1.1.0")
        ensure_pool.assert_called_once()
        versions_fn.assert_called_once()

        # Acquire must not re-run _ensure_pool_and_template or platform_versions,
        # and polling loops must never sleep 2 s.
        states = iter(
            [
                {"status": {"state": "ACTOR_STATE_STARTING"}},
                {
                    "metadata": {"uid": "actor-uid-1"},
                    "status": {
                        "state": "ACTOR_STATE_RUNNING",
                        "assignedNode": "node-1",
                        "workerAssignment": {"workerPod": "ns/w-1"},
                    },
                },
                {
                    "metadata": {"uid": "actor-uid-1"},
                    "status": {
                        "state": "ACTOR_STATE_RUNNING",
                        "assignedNode": "node-1",
                        "workerAssignment": {"workerPod": "ns/w-1"},
                    },
                },
            ]
        )
        health_calls = iter([RuntimeError("booting"), {"status": "UP"}])

        def fake_health(_url: str) -> Dict[str, Any]:
            nxt = next(health_calls)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt

        class FakeProc:
            def poll(self) -> None:
                return None

            def terminate(self) -> None:
                pass

            def wait(self, timeout: float = 5) -> int:
                return 0

        with (
            patch.object(
                adapter,
                "_ensure_pool_and_template",
                side_effect=AssertionError("setup must not run in acquire after prepare"),
            ),
            patch.object(
                adapter,
                "platform_versions",
                side_effect=AssertionError("versions must not run in acquire after prepare"),
            ),
            patch.object(
                adapter,
                "_ate",
                return_value=subprocess.CompletedProcess(["kubectl-ate"], 0, "{}", ""),
            ),
            patch.object(adapter, "_actor_json", side_effect=lambda _a: next(states)),
            patch(
                "benchmark.adapters.substrate.subprocess.Popen",
                return_value=FakeProc(),
            ),
            patch("benchmark.adapters.substrate.health", side_effect=fake_health),
        ):
            handle = adapter.acquire(
                {
                    "image": GHCR_STATUS_API_IMAGE,
                    "actor_name": "django-prep",
                    "resources": {"cpu": "2", "memory": "4Gi"},
                }
            )

        self.assertEqual(handle.meta["health"], {"status": "UP"})
        self.assertEqual(handle.meta["platform_versions"]["ate_version"], "v1.1.0")
        self.assertTrue(len(sleeps) >= 2, sleeps)
        self.assertTrue(all(0.0 < s <= POLL_MAX_S for s in sleeps), sleeps)


class AgentSandboxLaunchTests(unittest.TestCase):
    def test_default_uses_image_entrypoint_without_command_override(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        image = GHCR_STATUS_API_IMAGE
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
                return_value={"uid": "uid-1", "node_name": "n1", "node_ip": "10.0.0.1"},
            ),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="n1",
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
        self.assertNotIn("command", container)
        self.assertTrue(handle.meta["uses_image_entrypoint"])
        self.assertEqual(container["env"], [{"name": "SWEPERF_DISABLE_INTERNAL_SLEEP", "value": "1"}])
        self.assertEqual(
            manifest["spec"]["podTemplate"]["spec"]["nodeSelector"][
                "kubernetes.io/hostname"
            ],
            "n1",
        )

    def test_explicit_container_command_applied(self) -> None:
        adapter = AgentSandboxAdapter(namespace="benchmark")
        with (
            patch.object(adapter, "_kubectl") as kubectl,
            patch.object(
                adapter,
                "_wait_ready",
                return_value={"status": {"selector": "x=1"}},
            ),
            patch.object(adapter, "_pod_name", return_value="sweperf-cmd-pod"),
            patch(
                "benchmark.adapters.agent_sandbox.resolve_pod_placement",
                return_value={"uid": "uid-2", "node_name": "n1", "node_ip": "10.0.0.2"},
            ),
            patch(
                "benchmark.adapters.placement.resolve_workload_node",
                return_value="n1",
            ),
        ):
            adapter.acquire(
                {
                    "image": GHCR_STATUS_API_IMAGE,
                    "sandbox_name": "sweperf-cmd",
                    "container_command": STATUS_API_SHIM_COMMAND,
                }
            )
        manifest = json.loads(kubectl.call_args.kwargs["input_text"])
        container = manifest["spec"]["podTemplate"]["spec"]["containers"][0]
        self.assertEqual(container["command"], STATUS_API_SHIM_COMMAND)


if __name__ == "__main__":
    unittest.main()
