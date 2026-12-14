"""OpenSandbox BatchSandbox adapter for Scenario A."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Dict, Mapping, Optional

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxAdapterBase
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import (
    probe_pod_cgroup_reclaim,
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
        sdk = self._load_sdk()
        image = str(config.get("image", "")).strip()
        if not image:
            raise ValueError("an image reference is required")
        cpu, memory = resolve_cpu_memory(config)
        command = self._container_command(config)
        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        env = {
            "SWEPERF_DISABLE_INTERNAL_SLEEP": "1",
            **dict(config.get("container_env") or {}),
        }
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
            resource={"cpu": cpu, "memory": memory},
            entrypoint=list(command),
            connection_config=self._connection_config(),
            health_check_polling_interval=timedelta(
                milliseconds=self.poll_interval_s * 1000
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
                "native_idle_policy": {
                    "idle_policy": "none",
                    "auto_suspend": False,
                    "client_transport_paused_during_idle": True,
                },
                "platform_versions": {
                    "sdk": sdk.version,
                    "backend": "opensandbox_batch",
                },
            },
        )
        self._record_launch_meta(
            handle,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
            extra={
                "resource_accounting_boundary": "opensandbox_sdk_guest_metrics",
                "resource_limits": {"cpu": cpu, "memory": memory},
            },
        )
        self._capture_batch_resources(handle)
        self._capture_deployed_versions(
            handle,
            deployments=("opensandbox-server", "opensandbox-controller-manager"),
        )
        return handle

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
                break
            if got.returncode != 0:
                last_error = (got.stderr or got.stdout or "").strip()[:500]
            self._sleeper(1)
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
            self._sleeper(1)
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
        return result
