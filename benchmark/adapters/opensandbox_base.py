"""Shared synchronous OpenSandbox SDK adapter support for Scenario A."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, Mapping, Optional, Sequence
from urllib.parse import quote

from benchmark.adapters.base import (
    POLL_INITIAL_S,
    JobHandle,
    LogicalHandle,
    build_probe_result,
    mono_ns_from_clock,
    sleep_backoff,
)
from benchmark.adapters.workload_launch import (
    merge_launch_meta,
    resolve_container_command,
)
from benchmark.verifiers.django_11099 import IN_SANDBOX_DJANGO_VALIDATOR


WORKSPACE_PATHS = [
    "edit_file.py",
    "reproduce_issue.py",
    "django/contrib/auth/validators.py",
]

_WORKSPACE_READER = """\
import json
from pathlib import Path

paths = %r
files = {}
status = {}
errors = []
for rel in paths:
    path = Path("/testbed") / rel
    try:
        files[rel] = path.read_text()
        status[rel] = "present"
    except FileNotFoundError:
        status[rel] = "missing"
    except OSError as exc:
        status[rel] = "transport_failure"
        errors.append(f"{rel}: {exc}")
print(json.dumps({"files": files, "path_status": status, "errors": errors}))
""" % (WORKSPACE_PATHS,)


@dataclass
class OpenSandboxSDK:
    SandboxSync: Any
    SandboxManagerSync: Any
    ConnectionConfigSync: Any
    IdlePolicy: Any
    SandboxApiException: Any
    version: str


class OpenSandboxAdapterBase:
    """Common SDK, command, verifier, metric and transport behavior."""

    name = "opensandbox"

    def __init__(
        self,
        *,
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
        sdk: Optional[OpenSandboxSDK] = None,
        clock: Any = time.monotonic,
        sleeper: Any = time.sleep,
    ) -> None:
        self.domain = domain or os.environ.get("OPEN_SANDBOX_DOMAIN") or "localhost:8080"
        self.api_key = api_key or os.environ.get("OPEN_SANDBOX_API_KEY")
        self.protocol = protocol
        self.request_timeout_s = request_timeout_s
        self.ready_timeout_s = ready_timeout_s
        self.poll_interval_s = poll_interval_s
        self.reclaim_timeout_s = reclaim_timeout_s
        self.use_server_proxy = use_server_proxy
        self.system_namespace = system_namespace
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.context = context
        self._sdk = sdk
        self._clock = clock
        self._sleeper = sleeper
        self._sandbox: Any = None
        self._transport_up = False
        # When True, idle monitoring must not reconnect the SDK transport.
        self._transport_paused = False
        self._resource_state: Dict[str, Any] = {}

    def _load_sdk(self) -> OpenSandboxSDK:
        if self._sdk is not None:
            return self._sdk
        try:
            import opensandbox
            from opensandbox.config.connection_sync import ConnectionConfigSync
            from opensandbox.exceptions import SandboxApiException
            from opensandbox.models.sandboxes import IdlePolicy
            from opensandbox.sync.manager import SandboxManagerSync
            from opensandbox.sync.sandbox import SandboxSync
        except ImportError as exc:
            raise RuntimeError(
                "OpenSandbox Python SDK is unavailable; install "
                "'opensandbox==1.3.0' before running this adapter"
            ) from exc
        self._sdk = OpenSandboxSDK(
            SandboxSync=SandboxSync,
            SandboxManagerSync=SandboxManagerSync,
            ConnectionConfigSync=ConnectionConfigSync,
            IdlePolicy=IdlePolicy,
            SandboxApiException=SandboxApiException,
            version=str(getattr(opensandbox, "__version__", "unknown")),
        )
        return self._sdk

    def _connection_config(self) -> Any:
        sdk = self._load_sdk()
        return sdk.ConnectionConfigSync(
            domain=self.domain,
            api_key=self.api_key,
            protocol=self.protocol,
            request_timeout=timedelta(seconds=self.request_timeout_s),
            use_server_proxy=self.use_server_proxy,
        )

    def _container_command(self, config: Mapping[str, Any]) -> list[str]:
        return resolve_container_command(
            {
                **dict(config),
                "image": config.get("image"),
                "digest_label": config.get("digest_label"),
            }
        )

    def _set_sandbox(self, sandbox: Any) -> None:
        self._sandbox = sandbox
        self._transport_up = True
        self._resource_state = {}

    def _current_sandbox(self, handle: LogicalHandle) -> Any:
        sandbox = self._sandbox
        if sandbox is not None:
            return sandbox
        if self._transport_paused:
            raise RuntimeError(
                "opensandbox_transport_paused: refusing SDK reconnect during native idle"
            )
        sdk = self._load_sdk()
        sandbox = sdk.SandboxSync.connect(
            str(handle.meta["sandbox_id"]),
            connection_config=self._connection_config(),
            connect_timeout=timedelta(seconds=self.ready_timeout_s),
            health_check_polling_interval=timedelta(milliseconds=self.poll_interval_s * 1000),
        )
        self._set_sandbox(sandbox)
        self._transport_paused = False
        return sandbox

    def pause_transport(self) -> None:
        """Close only local SDK transport; do not pause or destroy the remote sandbox."""
        if self._sandbox is not None:
            try:
                self._sandbox.close()
            finally:
                self._sandbox = None
                self._transport_up = False
        self._transport_paused = True

    def ensure_transport(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Reconnect lazily and verify the application /health endpoint."""
        self._transport_paused = False
        t0 = self._clock()
        already_up = self._sandbox is not None and self._transport_up
        if not already_up:
            self._current_sandbox(handle)
        proxy_establish_s = 0.0 if already_up else self._clock() - t0
        t_health = self._clock()
        health = self.health(handle)
        if health.get("failure_class"):
            raise RuntimeError(f"OpenSandbox transport /health failed: {health}")
        return {
            "already_up": already_up,
            "proxy_establish_s": proxy_establish_s,
            "health_s": self._clock() - t_health,
        }

    def _command_result(
        self, handle: LogicalHandle, argv: Sequence[str]
    ) -> Dict[str, Any]:
        try:
            execution = self._current_sandbox(handle).commands.run(list(argv))
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "failure_class": "transport_failure",
                "error": str(exc),
            }
        exit_code = getattr(execution, "exit_code", None)
        error = getattr(execution, "error", None)
        if exit_code is None and error is not None:
            exit_code = getattr(error, "exit_code", None)
        text = getattr(execution, "text", "") or ""
        if exit_code is None:
            ok = error is None
        else:
            ok = int(exit_code) == 0
        return {
            "ok": ok,
            "exit_code": exit_code,
            "text": text,
            "error": str(error) if error is not None else "",
            "failure_class": "" if ok else "command_failure",
        }

    def _run_command(self, handle: LogicalHandle, argv: Sequence[str]) -> str:
        result = self._command_result(handle, argv)
        if not result.get("ok"):
            raise RuntimeError(
                f"OpenSandbox command failed: {result.get('error') or result}"
            )
        return str(result.get("text") or "")

    def probe_first_command(self, handle: LogicalHandle, nonce: str) -> Dict[str, Any]:
        """Execute a non-mutating nonce command through OpenSandbox's normal execd path (LC02)."""
        result = self._command_result(
            handle,
            [
                "/bin/sh",
                "-c",
                'cd /tmp 2>/dev/null || true; printf "%s" "$1"',
                "probe",
                nonce,
            ],
        )
        ok = bool(result.get("ok"))
        return build_probe_result(
            nonce,
            exit_code=int(result.get("exit_code", 0 if ok else 1)),
            stdout=str(result.get("text") or ""),
            stderr=str(result.get("stderr") or result.get("error") or ""),
            transport="opensandbox_sdk_execd",
        )

    def execute_range(
        self, handle: LogicalHandle, start_step: int, end_step: int
    ) -> JobHandle:
        if start_step < 1 or end_step < start_step:
            raise ValueError("step range must satisfy 1 <= start_step <= end_step")
        payload = json.dumps(
            {"start_step": start_step, "end_step": end_step},
            separators=(",", ":"),
        )
        command = [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "-X",
            "POST",
            "http://localhost:80/execute",
            "-H",
            "Content-Type: application/json",
            "-d",
            payload,
        ]
        result = self._command_result(handle, command)
        if not result.get("ok"):
            raise RuntimeError(
                f"replay submit failed: {result.get('error') or result}"
            )
        try:
            response = json.loads(str(result.get("text") or ""))
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"replay submit returned invalid JSON: {result.get('text')}"
            ) from exc
        if not isinstance(response, dict):
            raise RuntimeError(
                f"replay submit returned non-object JSON: {response}"
            )
        job_id = response.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise RuntimeError(f"replay submit did not return job_id: {response}")
        return JobHandle(job_id=job_id, start_step=start_step, end_step=end_step)

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        command = [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "http://localhost:80/status?job_id="
            + quote(job.job_id, safe=""),
        ]
        result = self._command_result(handle, command)
        if not result.get("ok"):
            return {
                "status": "FAILED",
                "failure_class": "transport_failure",
                "error": result.get("error") or result,
            }
        try:
            data = json.loads(str(result.get("text") or ""))
        except json.JSONDecodeError:
            return {
                "status": "FAILED",
                "failure_class": "replay_status_invalid_json",
                "error": str(result.get("text") or "")[:500],
            }
        if not isinstance(data, dict):
            return {
                "status": "FAILED",
                "failure_class": "replay_status_invalid_json",
                "error": "status response was not an object",
            }
        return data

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        command = [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "http://localhost:80/health",
        ]
        result = self._command_result(handle, command)
        if not result.get("ok"):
            return {
                "status": "DOWN",
                "failure_class": "transport_failure",
                "error": result.get("error") or result,
            }
        try:
            data = json.loads(str(result.get("text") or ""))
        except json.JSONDecodeError:
            return {
                "status": "DOWN",
                "failure_class": "health_invalid_json",
                "error": str(result.get("text") or "")[:500],
            }
        return data if isinstance(data, dict) else {
            "status": "DOWN",
            "failure_class": "health_invalid_json",
            "error": "health response was not an object",
        }

    def verify_trace_sha256(
        self, handle: LogicalHandle, expected: str
    ) -> Dict[str, Any]:
        result = self._command_result(handle, ["sha256sum", "/trace.json"])
        if not result.get("ok"):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": result.get("error") or result,
                "expected": expected,
            }
        actual = str(result.get("text") or "").strip().split()[0] if result.get("text") else ""
        return {
            "ok": actual == expected,
            "actual": actual,
            "expected": expected,
            "failure_class": "" if actual == expected else "trace_sha256_mismatch",
        }

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        result = self._command_result(
            handle,
            ["python3", "-c", _WORKSPACE_READER],
        )
        if not result.get("ok"):
            return {
                "files": {},
                "path_status": {},
                "transport_ok": False,
                "error": result.get("error") or result,
            }
        try:
            data = json.loads(str(result.get("text") or "").strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {
                "files": {},
                "path_status": {},
                "transport_ok": False,
                "error": f"bad_json: {result.get('text')}",
            }
        if not isinstance(data, dict):
            return {
                "files": {},
                "path_status": {},
                "transport_ok": False,
                "error": "workspace reader returned non-object JSON",
            }
        errors = data.get("errors") or []
        path_status = data.get("path_status") or {}
        transport_ok = not errors and all(
            value != "transport_failure" for value in path_status.values()
        )
        return {
            "files": data.get("files") or {},
            "path_status": path_status,
            "transport_ok": transport_ok,
            "error": "; ".join(errors) if errors else "",
        }

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        return self.read_workspace_detailed(handle)["files"]

    def run_in_sandbox_django_validator(
        self, handle: LogicalHandle
    ) -> Dict[str, Any]:
        result = self._command_result(
            handle,
            ["python3", "-c", IN_SANDBOX_DJANGO_VALIDATOR],
        )
        if not result.get("ok"):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": result.get("error") or result,
            }
        try:
            return json.loads(str(result.get("text") or "").strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"bad_json: {result.get('text')}",
            }

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        if self._transport_paused and self._sandbox is None:
            # Passive idle: no SDK reconnect. Subclasses (Batch) should override
            # with host/API CR observations; default stays explicitly unknown.
            return {
                "exists": None,
                "sandbox_id": handle.meta.get("sandbox_id"),
                "state": None,
                "unavailable_reason": "sdk_transport_paused_lifecycle_unknown",
                "reason": "sdk_transport_paused_no_reconnect",
                "passive": True,
                "origin": handle.meta.get("origin"),
                "native_idle_policy": handle.meta.get("native_idle_policy"),
            }
        try:
            info = self._current_sandbox(handle).get_info()
        except Exception as exc:  # noqa: BLE001
            return {
                "exists": False,
                "sandbox_id": handle.meta.get("sandbox_id"),
                "error": str(exc),
            }
        if isinstance(info, Mapping):
            data = dict(info)
        elif hasattr(info, "model_dump"):
            data = info.model_dump(mode="json", by_alias=True)
        else:
            data = {"status": getattr(info, "status", None)}
        status = data.get("status") or {}
        return {
            "exists": True,
            "sandbox_id": handle.meta.get("sandbox_id"),
            "state": status.get("state") if isinstance(status, Mapping) else status,
            "reason": status.get("reason") if isinstance(status, Mapping) else None,
            "allocation": data.get("allocation"),
            "origin": handle.meta.get("origin"),
            "native_idle_policy": handle.meta.get("native_idle_policy"),
        }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        if self._transport_paused and self._sandbox is None:
            return {
                "unavailable_reason": "opensandbox_transport_paused_no_sdk_metrics",
                "source": "opensandbox_passive_idle",
                "accounting_boundary": "opensandbox_sdk_guest_metrics_unavailable_while_paused",
                "cpu_usage_seconds_estimate": True,
                "note": (
                    "Passive idle: refusing SDK reconnect. Prefer host/pod-cgroup "
                    "sampling (Batch) or host Firecracker observations (Fast)."
                ),
            }
        try:
            metrics = self._current_sandbox(handle).get_metrics()
        except Exception as exc:  # noqa: BLE001
            return {
                "unavailable_reason": f"opensandbox_metrics_error:{exc}",
                "source": "opensandbox_sdk_metrics",
                "accounting_boundary": "opensandbox_sdk_guest_metrics",
            }
        if isinstance(metrics, Mapping):
            data = dict(metrics)
        elif hasattr(metrics, "model_dump"):
            data = metrics.model_dump(mode="json", by_alias=True)
        else:
            data = {
                "cpu_count": getattr(metrics, "cpu_count", None),
                "cpu_used_percentage": getattr(metrics, "cpu_used_percentage", None),
                "memory_used_in_mib": getattr(metrics, "memory_used_in_mib", None),
            }
        try:
            cpu_count = float(data.get("cpu_count"))
            cpu_percent = float(data.get("cpu_used_percentage"))
            memory_mib = float(data.get("memory_used_in_mib"))
        except (TypeError, ValueError):
            return {
                "unavailable_reason": "opensandbox_metrics_fields_missing",
                "source": "opensandbox_sdk_metrics",
                "accounting_boundary": "opensandbox_sdk_guest_metrics",
            }
        now = self._clock()
        identity = f"opensandbox:{handle.meta.get('sandbox_id')}"
        cpu_seconds = 0.0
        previous = self._resource_state
        if previous and previous.get("identity") == identity:
            dt = now - float(previous["t_mono"])
            if dt > 0:
                avg_fraction = (
                    float(previous["cpu_used_percentage"]) + cpu_percent
                ) / 200.0
                cpu_seconds = float(previous["cpu_usage_seconds"]) + (
                    avg_fraction * cpu_count * dt
                )
        self._resource_state = {
            "identity": identity,
            "t_mono": now,
            "cpu_used_percentage": cpu_percent,
            "cpu_usage_seconds": cpu_seconds,
        }
        return {
            "cpu_usage_seconds": cpu_seconds,
            "cpu_usage_seconds_estimate": True,
            "cpu_count": cpu_count,
            "cpu_used_percentage": cpu_percent,
            "memory_bytes": memory_mib * 1024.0 ** 2,
            "memory_used_in_mib": memory_mib,
            "source": "opensandbox_sdk_metrics_percentage_integral",
            "cgroup_identity": identity,
            "accounting_boundary": "opensandbox_sdk_guest_metrics",
        }

    def _destroy_and_wait(self, handle: LogicalHandle) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "sandbox_id": handle.meta.get("sandbox_id"),
        }
        try:
            sandbox = self._current_sandbox(handle)
            sandbox.destroy()
            self._sandbox = None
            self._transport_up = False
        except Exception as exc:  # noqa: BLE001
            result["destroy_error"] = str(exc)
            result["unavailable_reason"] = "sdk_destroy_failed"
            return result

        sdk = self._load_sdk()
        manager = sdk.SandboxManagerSync.create(self._connection_config())
        deadline = self._clock() + self.reclaim_timeout_s
        last_error = ""
        poll_s = POLL_INITIAL_S
        try:
            while self._clock() < deadline:
                try:
                    manager.get_sandbox_info(str(handle.meta["sandbox_id"]))
                    last_error = "sandbox_info_still_present"
                except sdk.SandboxApiException as exc:
                    if getattr(exc, "status_code", None) == 404:
                        result["logical_deleted"] = True
                        logical_ns = mono_ns_from_clock(self._clock)
                        result["logical_deleted_t_mono_ns"] = logical_ns
                        result["logical_deleted_t_mono"] = logical_ns / 1_000_000_000.0
                        break
                    last_error = str(exc)
                except Exception as exc:  # noqa: BLE001
                    last_error = str(exc)
                poll_s = sleep_backoff(
                    self._sleeper, poll_s, deadline - self._clock()
                )
            if not result["logical_deleted"]:
                result["unavailable_reason"] = "sdk_get_info_timeout"
                result["get_info_error"] = last_error[:500]
        finally:
            manager.close()
        return result

    def release(self, handle: LogicalHandle) -> None:
        self.release_with_reclaim(handle)

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        result = self._destroy_and_wait(handle)
        if not result.get("destroy_error"):
            probe = self._probe_physical_reclaim(handle)
            logical_deleted = bool(
                result.get("logical_deleted")
                or probe.get("logical_deleted")
            )
            logical_ns = (
                result.get("logical_deleted_t_mono_ns")
                or probe.get("logical_deleted_t_mono_ns")
            )
            logical_s = (
                result.get("logical_deleted_t_mono")
                or probe.get("logical_deleted_t_mono")
            )
            result.update(probe)
            result["logical_deleted"] = logical_deleted
            if logical_ns is not None:
                result["logical_deleted_t_mono_ns"] = logical_ns
                result["logical_deleted_t_mono"] = logical_s
        return result

    def _probe_physical_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        raise NotImplementedError

    def _kubectl_base(self) -> list[str]:
        cmd = ["kubectl"]
        if self.kubeconfig:
            cmd += ["--kubeconfig", self.kubeconfig]
        if self.context:
            cmd += ["--context", self.context]
        return cmd

    def _kubectl(
        self,
        *args: str,
        check: bool = True,
        timeout_s: float = 30.0,
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [*self._kubectl_base(), *args],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if check and result.returncode != 0:
            raise RuntimeError(
                f"kubectl {' '.join(args)} failed "
                f"(rc={result.returncode}): {result.stderr.strip()}"
            )
        return result

    def _kubectl_json(self, *args: str) -> Dict[str, Any]:
        result = self._kubectl(*args, "-o", "json", check=False)
        if result.returncode != 0:
            return {}
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError("kubectl returned invalid JSON") from exc
        return data if isinstance(data, dict) else {}

    def _record_launch_meta(
        self,
        handle: LogicalHandle,
        *,
        image: str,
        command: Sequence[str],
        cpu: str,
        memory: str,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> None:
        merge_launch_meta(
            handle.meta,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
            extra=extra,
        )

    def _capture_deployed_versions(
        self,
        handle: LogicalHandle,
        *,
        deployments: Sequence[str],
        daemonsets: Sequence[str] = (),
    ) -> None:
        """Record deployed OpenSandbox images; never infer version from SDK only."""
        versions: Dict[str, Any] = {
            "sdk": str(
                (handle.meta.get("platform_versions") or {}).get("sdk") or ""
            ),
            "system_namespace": self.system_namespace,
        }
        for name in deployments:
            proc = self._kubectl(
                "get",
                "deployment",
                name,
                "-n",
                self.system_namespace,
                "-o",
                "json",
                check=False,
            )
            if proc.returncode != 0:
                versions[f"{name}_image"] = None
                versions[f"{name}_probe_error"] = (
                    proc.stderr or proc.stdout or ""
                )[:300]
                continue
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                versions[f"{name}_image"] = None
                versions[f"{name}_probe_error"] = "invalid_json"
                continue
            containers = (
                (((data.get("spec") or {}).get("template") or {}).get("spec") or {})
                .get("containers")
                or []
            )
            versions[f"{name}_image"] = (
                containers[0].get("image") if containers else None
            )
        for name in daemonsets:
            proc = self._kubectl(
                "get",
                "daemonset",
                name,
                "-n",
                self.system_namespace,
                "-o",
                "json",
                check=False,
            )
            if proc.returncode != 0:
                versions[f"{name}_image"] = None
                versions[f"{name}_probe_error"] = (
                    proc.stderr or proc.stdout or ""
                )[:300]
                continue
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                versions[f"{name}_image"] = None
                versions[f"{name}_probe_error"] = "invalid_json"
                continue
            containers = (
                (((data.get("spec") or {}).get("template") or {}).get("spec") or {})
                .get("containers")
                or []
            )
            versions[f"{name}_image"] = (
                containers[0].get("image") if containers else None
            )
        handle.meta["platform_versions"] = {
            **dict(handle.meta.get("platform_versions") or {}),
            **versions,
        }
