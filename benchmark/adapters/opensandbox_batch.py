"""OpenSandbox BatchSandbox adapter for Scenario A."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Dict, Mapping, Optional

from benchmark.adapters.base import (
    POLL_INITIAL_S,
    POLL_MAX_S,
    LogicalHandle,
    mono_ns_from_clock,
    sleep_backoff,
)
from benchmark.adapters.opensandbox_base import OpenSandboxAdapterBase
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import (
    probe_pod_cgroup_reclaim,
    read_pod_cgroup_counters,
    resolve_pod_placement,
)


class OpenSandboxBatchAdapter(OpenSandboxAdapterBase):
    name = "opensandbox_batch"

    def __init__(
        self,
        *,
        namespace: str = "opensandbox",
        domain: Optional[str] = None,
        api_key: Optional[str] = None,
        protocol: str = "http",
        request_timeout_s: float = 60.0,
        ready_timeout_s: float = 300.0,
        poll_interval_s: float = 0.5,
        reclaim_timeout_s: float = 120.0,
        use_server_proxy: bool = False,
        system_namespace: str = "opensandbox-system",
        kubeconfig: Optional[str] = None,
        context: Optional[str] = None,
        ssh_user: str = "root",
        sdk: Any = None,
    ) -> None:
        super().__init__(
            domain=domain,
            api_key=api_key,
            protocol=protocol,
            request_timeout_s=request_timeout_s,
            ready_timeout_s=ready_timeout_s,
            poll_interval_s=poll_interval_s,
            reclaim_timeout_s=reclaim_timeout_s,
            use_server_proxy=use_server_proxy,
            system_namespace=system_namespace,
            kubeconfig=kubeconfig,
            context=context,
            sdk=sdk,
        )
        if not namespace.strip():
            raise ValueError("namespace must not be empty")
        self.namespace = namespace
        self.ssh_user = ssh_user
        self._prepared = False
        self._prepared_node: Optional[str] = None
        self._prepared_versions: Optional[Dict[str, Any]] = None

    def prepare(self, config: Mapping[str, Any]) -> Dict[str, Any]:
        """One-time node & deployed controller version discovery outside acquire."""
        from benchmark.adapters.placement import resolve_workload_node

        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        expected_node = resolve_workload_node(kubectl_cmd=self._kubectl_base())
        sdk = self._load_sdk()
        dummy = LogicalHandle(
            platform=self.name,
            identity=f"{namespace}/prepare",
            meta={
                "platform_versions": {
                    "sdk": sdk.version,
                    "backend": "opensandbox_batch",
                }
            },
        )
        self._capture_deployed_versions(
            dummy,
            deployments=("opensandbox-server", "opensandbox-controller-manager"),
        )
        versions = dict(dummy.meta.get("platform_versions") or {})
        self._prepared = True
        self._prepared_node = expected_node
        self._prepared_versions = versions
        return {
            "namespace": namespace,
            "expected_node": expected_node,
            "platform_versions": versions,
        }

    def _capture_batch_resources(self, handle: LogicalHandle) -> None:
        sandbox_id = str(handle.meta["sandbox_id"])
        cr = self._kubectl(
            "get",
            "batchsandbox",
            sandbox_id,
            "-n",
            self.namespace,
            "-o",
            "json",
            check=False,
        )
        if cr.returncode != 0:
            handle.meta["batchsandbox_resource_probe"] = {
                "available": False,
                "error": (cr.stderr or cr.stdout or "")[:500],
            }
            return
        try:
            data = json.loads(cr.stdout)
        except json.JSONDecodeError:
            handle.meta["batchsandbox_resource_probe"] = {
                "available": False,
                "error": "batchsandbox JSON parse failure",
            }
            return
        uid = str((data.get("metadata") or {}).get("uid") or "")
        handle.meta["batchsandbox_uid"] = uid
        pods = self._kubectl(
            "get",
            "pods",
            "-n",
            self.namespace,
            "-o",
            "json",
            check=False,
        )
        names = []
        placements = {}
        if pods.returncode == 0:
            try:
                pod_data = json.loads(pods.stdout)
            except json.JSONDecodeError:
                pod_data = {}
            for item in pod_data.get("items") or []:
                refs = ((item.get("metadata") or {}).get("ownerReferences") or [])
                if any(str(ref.get("uid") or "") == uid for ref in refs):
                    name = str((item.get("metadata") or {}).get("name") or "")
                    if name:
                        names.append(name)
                        placements[name] = resolve_pod_placement(
                            self._kubectl_base(), self.namespace, name
                        )
        handle.meta["batchsandbox_pod_names"] = names
        handle.meta["batchsandbox_pod_placements"] = placements
        handle.meta["batchsandbox_resource_probe"] = {
            "available": bool(uid and names),
            "uid": uid,
            "pod_names": names,
        }

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        from benchmark.adapters.placement import (
            qos_class,
            resolve_workload_node,
            verify_placement,
        )

        sdk = self._load_sdk()
        image = str(config.get("image", "")).strip()
        if not image:
            raise ValueError("an image reference is required")
        cpu, memory = resolve_cpu_memory(config)
        command = self._container_command(config)
        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        if self._prepared and self._prepared_node:
            expected_node = self._prepared_node
        else:
            expected_node = resolve_workload_node(kubectl_cmd=self._kubectl_base())
        env = {
            "SWEPERF_DISABLE_INTERNAL_SLEEP": "1",
            **dict(config.get("container_env") or {}),
        }
        # Match requests to limits so Batch lands Guaranteed like NP/AS (frozen
        # cpu/memory contract unchanged). Default OS create was Burstable.
        resource = {"cpu": cpu, "memory": memory}
        sdk_poll_s = min(self.poll_interval_s, POLL_MAX_S)
        sandbox = sdk.SandboxSync.create(
            image,
            timeout=None,
            ready_timeout=timedelta(seconds=self.ready_timeout_s),
            env=env,
            metadata={
                "scenario": "scenario-a",
                "platform": self.name,
                "digest_label": str(config.get("digest_label") or ""),
            },
            resource=resource,
            resource_requests=resource,
            entrypoint=list(command),
            connection_config=self._connection_config(),
            health_check_polling_interval=timedelta(
                milliseconds=sdk_poll_s * 1000
            ),
        )
        self._set_sandbox(sandbox)
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{namespace}/{sandbox.id}",
            meta={
                "sandbox_id": sandbox.id,
                "namespace": namespace,
                "transport": "opensandbox_sdk",
                "backend": "batchsandbox",
                "origin": "unknown",
                "expected_node": expected_node,
                "native_idle_policy": {
                    "idle_policy": "none",
                    "auto_suspend": False,
                    "client_transport_paused_during_idle": True,
                },
                "platform_versions": (
                    dict(self._prepared_versions)
                    if self._prepared and self._prepared_versions is not None
                    else {
                        "sdk": sdk.version,
                        "backend": "opensandbox_batch",
                    }
                ),
            },
        )
        self._record_launch_meta(
            handle,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
            extra={
                # Prefer host-side Batch pod cgroup; SDK guest metrics are secondary.
                "resource_accounting_boundary": "opensandbox_batch_pod_cgroup_preferred",
                "resource_limits": {"cpu": cpu, "memory": memory},
                "resource_requests": {"cpu": cpu, "memory": memory},
                "qos_class_expected": qos_class(resource, resource),
            },
        )
        try:
            self._capture_batch_resources(handle)
            placements = dict(handle.meta.get("batchsandbox_pod_placements") or {})
            actual_nodes = {
                str((place or {}).get("node_name") or "")
                for place in placements.values()
            }
            actual_nodes.discard("")
            if len(actual_nodes) != 1:
                raise RuntimeError(
                    f"opensandbox_batch expected single worker placement on "
                    f"{expected_node!r}; got nodes={sorted(actual_nodes)!r}. "
                    "Run placement_preflight --apply-batch-template before the matrix "
                    "(default OS template tolerates control-plane via operator=Exists)."
                )
            actual = next(iter(actual_nodes))
            verify_placement(
                actual_node=actual, expected_node=expected_node, platform=self.name
            )
            handle.meta["node_name"] = actual
            if not self._prepared:
                self._capture_deployed_versions(
                    handle,
                    deployments=("opensandbox-server", "opensandbox-controller-manager"),
                )
            return handle
        except Exception:
            try:
                self.release(handle)
            except Exception:  # noqa: BLE001
                pass
            raise

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Passive Batch lifecycle via Kubernetes CR/Pod — never SDK reconnect."""
        if self._transport_paused and self._sandbox is None:
            return self._observe_lifecycle_via_k8s(handle, passive=True)
        # Prefer K8s even with transport up so lifecycle identity stays consistent.
        k8s = self._observe_lifecycle_via_k8s(handle, passive=False)
        if k8s.get("exists") is not None or k8s.get("unavailable_reason"):
            return k8s
        return super().observe_lifecycle(handle)

    def _observe_lifecycle_via_k8s(
        self, handle: LogicalHandle, *, passive: bool
    ) -> Dict[str, Any]:
        sandbox_id = str(handle.meta.get("sandbox_id") or "")
        namespace = str(handle.meta.get("namespace", self.namespace))
        base: Dict[str, Any] = {
            "sandbox_id": sandbox_id,
            "namespace": namespace,
            "passive": passive,
            "source": "kubernetes_batchsandbox_cr_pod",
            "origin": handle.meta.get("origin"),
            "native_idle_policy": handle.meta.get("native_idle_policy"),
        }
        if not sandbox_id:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "batchsandbox_id_missing",
            }
        try:
            cr = self._kubectl(
                "get",
                "batchsandbox",
                sandbox_id,
                "-n",
                namespace,
                "-o",
                "json",
                check=False,
            )
        except (OSError, FileNotFoundError) as exc:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": f"kubectl_unavailable:{exc}",
            }
        if kubectl_not_found(cr):
            return {
                **base,
                "exists": False,
                "state": "NotFound",
                "cr_present": False,
            }
        if cr.returncode != 0:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "batchsandbox_get_failed",
                "detail": (cr.stderr or cr.stdout or "")[:400],
            }
        try:
            data = json.loads(cr.stdout)
        except json.JSONDecodeError:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "batchsandbox_json_parse_failure",
            }
        meta = data.get("metadata") or {}
        status = data.get("status") or {}
        phase = (
            status.get("phase")
            or status.get("state")
            or status.get("status")
            or None
        )
        uid = str(meta.get("uid") or handle.meta.get("batchsandbox_uid") or "")
        pod_names = list(handle.meta.get("batchsandbox_pod_names") or [])
        pod_snapshots: list[Dict[str, Any]] = []
        for pod in pod_names:
            got = self._kubectl(
                "get",
                "pod",
                pod,
                "-n",
                namespace,
                "-o",
                "json",
                check=False,
            )
            if kubectl_not_found(got):
                pod_snapshots.append(
                    {"pod": pod, "exists": False, "phase": "NotFound"}
                )
                continue
            if got.returncode != 0:
                pod_snapshots.append(
                    {
                        "pod": pod,
                        "exists": None,
                        "phase": None,
                        "unavailable_reason": "pod_get_failed",
                        "detail": (got.stderr or got.stdout or "")[:300],
                    }
                )
                continue
            try:
                pdata = json.loads(got.stdout)
            except json.JSONDecodeError:
                pod_snapshots.append(
                    {
                        "pod": pod,
                        "exists": None,
                        "phase": None,
                        "unavailable_reason": "pod_json_parse_failure",
                    }
                )
                continue
            pmeta = pdata.get("metadata") or {}
            pstatus = pdata.get("status") or {}
            pod_snapshots.append(
                {
                    "pod": pod,
                    "exists": True,
                    "phase": pstatus.get("phase"),
                    "uid": pmeta.get("uid"),
                    "node_name": (pdata.get("spec") or {}).get("nodeName"),
                }
            )
        # If we have no cached pod names, attempt owner-ref discovery once.
        if not pod_names and uid:
            pods = self._kubectl(
                "get",
                "pods",
                "-n",
                namespace,
                "-o",
                "json",
                check=False,
            )
            if pods.returncode == 0:
                try:
                    pod_data = json.loads(pods.stdout)
                except json.JSONDecodeError:
                    pod_data = {}
                for item in pod_data.get("items") or []:
                    refs = ((item.get("metadata") or {}).get("ownerReferences") or [])
                    if any(str(ref.get("uid") or "") == uid for ref in refs):
                        name = str((item.get("metadata") or {}).get("name") or "")
                        pstatus = item.get("status") or {}
                        if name:
                            pod_snapshots.append(
                                {
                                    "pod": name,
                                    "exists": True,
                                    "phase": pstatus.get("phase"),
                                    "uid": (item.get("metadata") or {}).get("uid"),
                                    "node_name": (item.get("spec") or {}).get(
                                        "nodeName"
                                    ),
                                }
                            )
        unknown_pods = [p for p in pod_snapshots if p.get("exists") is None]
        return {
            **base,
            "exists": True,
            "state": phase,
            "cr_present": True,
            "cr_uid": uid,
            "pods": pod_snapshots,
            "pod_phases": [p.get("phase") for p in pod_snapshots],
            "unavailable_reason": (
                "batchsandbox_pod_observation_incomplete"
                if unknown_pods
                else None
            ),
        }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Prefer passive Batch pod-cgroup samples over SDK guest estimates.

        During native idle (`pause_transport`), never reconnect the SDK transport.
        Guest percentage integrals remain available only when transport is up and
        are explicitly labeled as estimates — not interchangeable with host cgroup.
        """
        pod_names = list(handle.meta.get("batchsandbox_pod_names") or [])
        placements = dict(handle.meta.get("batchsandbox_pod_placements") or {})
        if pod_names:
            pod = str(pod_names[0])
            place = dict(placements.get(pod) or {})
            if not place.get("uid") or not (place.get("node_ip") or place.get("node_name")):
                place = resolve_pod_placement(
                    self._kubectl_base(),
                    str(handle.meta.get("namespace", self.namespace)),
                    pod,
                )
                placements[pod] = place
                handle.meta["batchsandbox_pod_placements"] = placements
            node = str(place.get("node_ip") or place.get("node_name") or "")
            uid = str(place.get("uid") or "")
            counters = read_pod_cgroup_counters(
                node=node, pod_uid=uid, ssh_user=self.ssh_user
            )
            out: Dict[str, Any] = {
                **place,
                **counters,
                "accounting_boundary": "opensandbox_batch_pod_cgroup",
                "cpu_usage_seconds_estimate": False,
            }
            if "cpu_usage_seconds" in counters:
                out["source"] = "opensandbox_batch_pod_cgroup_v2_ssh"
                return out
            # Pod cgroup unavailable: keep explicit reason; do not wake SDK while paused.
            if self._transport_paused and self._sandbox is None:
                out["unavailable_reason"] = counters.get("unavailable_reason") or (
                    "opensandbox_batch_pod_cgroup_unavailable_transport_paused"
                )
                out["source"] = "opensandbox_batch_passive_idle"
                return out
            guest = super().sample_resources(handle)
            return {
                **guest,
                "pod_cgroup_unavailable_reason": counters.get("unavailable_reason"),
                "note": (
                    "Batch pod-cgroup unavailable; falling back to labeled SDK guest "
                    "estimate (not equivalent to host cumulative cgroup counters)."
                ),
            }
        if self._transport_paused and self._sandbox is None:
            return {
                "unavailable_reason": "opensandbox_batch_pod_names_missing_transport_paused",
                "source": "opensandbox_batch_passive_idle",
                "accounting_boundary": "opensandbox_batch_pod_cgroup",
                "cpu_usage_seconds_estimate": False,
            }
        return super().sample_resources(handle)

    def _probe_physical_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        sandbox_id = str(handle.meta["sandbox_id"])
        namespace = str(handle.meta.get("namespace", self.namespace))
        pod_names = list(handle.meta.get("batchsandbox_pod_names") or [])
        placements = dict(handle.meta.get("batchsandbox_pod_placements") or {})
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "probe": "batchsandbox_cr_and_pods",
        }
        deadline = self._clock() + self.reclaim_timeout_s
        cr_gone = False
        last_error = ""
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            got = self._kubectl(
                "get",
                "batchsandbox",
                sandbox_id,
                "-n",
                namespace,
                check=False,
            )
            if kubectl_not_found(got):
                cr_gone = True
                logical_ns = mono_ns_from_clock(self._clock)
                result["logical_deleted_t_mono_ns"] = logical_ns
                result["logical_deleted_t_mono"] = logical_ns / 1_000_000_000.0
                break
            if got.returncode != 0:
                last_error = (got.stderr or got.stdout or "").strip()[:500]
            poll_s = sleep_backoff(
                self._sleeper, poll_s, deadline - self._clock()
            )
        result["logical_deleted"] = cr_gone
        if not cr_gone:
            result["physically_reclaimed"] = False
            result["error"] = last_error or "batchsandbox still present"
            return result
        if not pod_names:
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "batchsandbox_pod_names_missing"
            return result
        all_pods_gone = True
        last_error = ""
        deadline = self._clock() + self.reclaim_timeout_s
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            all_pods_gone = True
            for pod in pod_names:
                got = self._kubectl(
                    "get",
                    "pod",
                    pod,
                    "-n",
                    namespace,
                    check=False,
                )
                if got.returncode == 0:
                    all_pods_gone = False
                elif not kubectl_not_found(got):
                    result["physically_reclaimed"] = None
                    result["unavailable_reason"] = "pod_get_api_or_transport_failure"
                    result["get_error"] = (got.stderr or got.stdout or "")[:500]
                    return result
            if all_pods_gone:
                break
            poll_s = sleep_backoff(
                self._sleeper, poll_s, deadline - self._clock()
            )
        result["physically_reclaimed"] = all_pods_gone
        if not all_pods_gone:
            result["error"] = last_error or "batchsandbox pod still present"
            return result
        probes = []
        for pod in pod_names:
            place = placements.get(pod) or {}
            probe = probe_pod_cgroup_reclaim(
                str(place.get("node_ip") or place.get("node_name") or ""),
                str(place.get("uid") or ""),
                ssh_user=self.ssh_user,
            )
            probes.append({"pod": pod, **probe})
        result["pod_cgroup_probes"] = probes
        if any(p.get("physically_reclaimed") is None for p in probes):
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "pod_cgroup_probe_unavailable"
        elif any(p.get("physically_reclaimed") is False for p in probes):
            result["physically_reclaimed"] = False
        else:
            result["physically_reclaimed"] = True
            reclaim_ns = mono_ns_from_clock(self._clock)
            result["reclaim_confirmed_t_mono_ns"] = reclaim_ns
            result["reclaim_confirmed_t_mono"] = reclaim_ns / 1_000_000_000.0
        return result
