"""OpenSandbox Fast Sandbox adapter for Scenario A."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any, Dict, Mapping, Optional

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxAdapterBase
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    resolve_cpu_memory,
)


class OpenSandboxFastAdapter(OpenSandboxAdapterBase):
    name = "opensandbox_fast"

    def __init__(
        self,
        *,
        template_id: Optional[str] = None,
        namespace: str = "opensandbox-dataplane",
        domain: Optional[str] = None,
        api_key: Optional[str] = None,
        protocol: str = "http",
        request_timeout_s: float = 60.0,
        ready_timeout_s: float = 600.0,
        poll_interval_s: float = 0.5,
        reclaim_timeout_s: float = 120.0,
        use_server_proxy: bool = False,
        system_namespace: str = "opensandbox-system",
        kubeconfig: Optional[str] = None,
        context: Optional[str] = None,
        idle_policy: Optional[Mapping[str, Any]] = None,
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
        self.template_id = template_id or os.environ.get(
            "OPENSANDBOX_FAST_TEMPLATE_ID"
        )
        self.namespace = namespace
        self.idle_policy = dict(idle_policy or {})

    def _verify_template(
        self,
        *,
        template_id: str,
        image: str,
        command: list[str],
        cpu: str,
        memory: str,
        disk: str,
    ) -> Dict[str, Any]:
        sdk = self._load_sdk()
        manager = sdk.SandboxManagerSync.create(self._connection_config())
        try:
            template = manager.get_template(template_id)
        finally:
            manager.close()
        if isinstance(template, Mapping):
            data = dict(template)
        elif hasattr(template, "model_dump"):
            data = template.model_dump(mode="json", by_alias=True)
        else:
            data = {
                "template_id": getattr(template, "template_id", ""),
                "image": getattr(template, "image", ""),
                "entrypoint": getattr(template, "entrypoint", None),
                "env": getattr(template, "env", None),
                "resource_limits": getattr(template, "resource_limits", None),
                "status": getattr(template, "status", None),
            }
        status = data.get("status") or {}
        phase = status.get("phase") if isinstance(status, Mapping) else getattr(status, "phase", "")
        if phase != "Succeeded":
            raise RuntimeError(
                f"Fast template {template_id} is not Succeeded (phase={phase!r})"
            )
        if str(data.get("image") or "") != image:
            raise RuntimeError(
                f"Fast template image mismatch: expected={image} actual={data.get('image')}"
            )
        if list(data.get("entrypoint") or []) != command:
            raise RuntimeError(
                f"Fast template entrypoint mismatch: expected={command} "
                f"actual={data.get('entrypoint')}"
            )
        env = data.get("env") or {}
        if str(env.get("SWEPERF_DISABLE_INTERNAL_SLEEP") or "") != "1":
            raise RuntimeError(
                "Fast template is missing SWEPERF_DISABLE_INTERNAL_SLEEP=1"
            )
        limits = data.get("resource_limits") or data.get("resourceLimits") or {}
        if (
            str(limits.get("cpu") or "") != cpu
            or str(limits.get("memory") or "") != memory
            or str(limits.get("disk") or "") != disk
        ):
            raise RuntimeError(
                "Fast template resource mismatch: "
                f"expected cpu={cpu} memory={memory} disk={disk} actual={limits}"
            )
        data["resource_limits"] = limits
        return data

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        sdk = self._load_sdk()
        image = str(config.get("image", "")).strip()
        if not image:
            raise ValueError("an image reference is required")
        template_id = str(
            config.get("template_id") or self.template_id or ""
        ).strip()
        if not template_id:
            raise ValueError(
                "opensandbox_fast requires template_id in platform config or "
                "OPENSANDBOX_FAST_TEMPLATE_ID"
            )
        cpu, memory = resolve_cpu_memory(config)
        resources = config.get("resources") or {}
        disk = str(
            config.get("disk")
            or (resources.get("disk") if isinstance(resources, Mapping) else "")
            or "2Gi"
        )
        command = self._container_command(config)
        template = self._verify_template(
            template_id=template_id,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
            disk=disk,
        )
        idle_policy = None
        idle_cfg = config.get("idle_policy") or self.idle_policy
        if idle_cfg:
            idle_policy = sdk.IdlePolicy.model_validate(dict(idle_cfg))
        sandbox = sdk.SandboxSync.create_from_template(
            template_id,
            timeout=timedelta(hours=1),
            ready_timeout=timedelta(seconds=self.ready_timeout_s),
            metadata={
                "scenario": "scenario-a",
                "platform": self.name,
                "digest_label": str(config.get("digest_label") or ""),
            },
            idle_policy=idle_policy,
            connection_config=self._connection_config(),
            health_check_polling_interval=timedelta(
                milliseconds=self.poll_interval_s * 1000
            ),
        )
        self._set_sandbox(sandbox)
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{self.namespace}/{sandbox.id}",
            meta={
                "sandbox_id": sandbox.id,
                "namespace": self.namespace,
                "template_id": template_id,
                "template_image": template.get("image"),
                "template_entrypoint": template.get("entrypoint"),
                "template_resource_limits": template.get("resource_limits"),
                "transport": "opensandbox_sdk",
                "backend": "fast_sandbox",
                "origin": "template",
                "native_idle_policy": {
                    "idle_policy": idle_cfg or "none",
                    "auto_suspend": bool(
                        isinstance(idle_cfg, Mapping)
                        and idle_cfg.get("idle_timeout_seconds")
                    ),
                    "client_transport_paused_during_idle": True,
                },
                "platform_versions": {
                    "sdk": sdk.version,
                    "backend": "opensandbox_fast",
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
                "resource_limits": {"cpu": cpu, "memory": memory, "disk": disk},
            },
        )
        self._capture_deployed_versions(
            handle,
            deployments=("opensandbox-server", "fast-sandbox-controller"),
            daemonsets=("firecracker-runtime",),
        )
        return handle

    def _probe_physical_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        sandbox_id = str(handle.meta["sandbox_id"])
        namespace = str(handle.meta.get("namespace", self.namespace))
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "probe": "fast_sandbox_cr_notfound",
            "physical_boundary": "fast_sandbox_cr_only",
        }
        deadline = self._clock() + self.reclaim_timeout_s
        last_error = ""
        while self._clock() < deadline:
            got = self._kubectl(
                "get",
                "sandboxes.sandbox.fast.io",
                sandbox_id,
                "-n",
                namespace,
                check=False,
            )
            if kubectl_not_found(got):
                result["logical_deleted"] = True
                result["physically_reclaimed"] = None
                result["unavailable_reason"] = "fast_guest_host_cgroup_reclaim_not_probed"
                return result
            if got.returncode != 0:
                last_error = (got.stderr or got.stdout or "").strip()[:500]
            self._sleeper(1)
        result["physically_reclaimed"] = False
        result["error"] = last_error or "Fast Sandbox CR still present"
        return result
