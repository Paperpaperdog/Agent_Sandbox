"""SIGs Agent Sandbox adapter for the Scenario A driver."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import uuid
from typing import Any, Callable, Dict, Mapping, Optional
from urllib.parse import quote

from benchmark.adapters.base import (
    POLL_INITIAL_S,
    POLL_MAX_S,
    JobHandle,
    LogicalHandle,
    build_probe_result,
    mono_ns_from_clock,
    sleep_backoff,
)
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    merge_launch_meta,
    resolve_container_command,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import (
    probe_pod_cgroup_reclaim,
    resolve_pod_placement,
    sample_native_pod_resources,
)
from benchmark.verifiers.django_11099 import IN_SANDBOX_DJANGO_VALIDATOR


_REPLAY_SUMMARY = re.compile(
    r"\[Job (?P<job_id>[^\]]+)\] Finished with status: "
    r"(?P<status>[A-Z]+) \(Last Completed Step: (?P<completed_step>\d+), "
    r"Exit Code: (?P<exit_code>-?\d+), Execution Duration: [^)]+\)"
)
_WORKSPACE_PATHS = (
    "edit_file.py",
    "reproduce_issue.py",
    "django/contrib/auth/validators.py",
)
_WORKSPACE_READER = """\
import json
from pathlib import Path

paths = %r
files = {}
status = {}
for rel in paths:
    path = Path("/testbed") / rel
    try:
        files[rel] = path.read_text()
        status[rel] = "present"
    except FileNotFoundError:
        status[rel] = "missing"
print(json.dumps({"files": files, "path_status": status}))
""" % (list(_WORKSPACE_PATHS),)


class AgentSandboxAdapter:
    """Manage a Sandbox CR and replay jobs through its in-container HTTP API."""

    name = "agent_sandbox"

    def __init__(
        self,
        namespace: str = "benchmark",
        cpu: str = "2",
        memory: str = "4Gi",
        replay_port: int = 80,
        poll_interval_s: float = 0.5,
        ready_timeout_s: float = 180.0,
        delete_timeout_s: float = 60.0,
        reclaim_timeout_s: float = 120.0,
        kubeconfig: Optional[str] = None,
        context: Optional[str] = None,
        ssh_user: str = "root",
    ) -> None:
        if not namespace.strip():
            raise ValueError("namespace must not be empty")
        if not 1 <= replay_port <= 65535:
            raise ValueError("replay_port must be between 1 and 65535")
        if poll_interval_s <= 0 or ready_timeout_s <= 0 or delete_timeout_s <= 0:
            raise ValueError("poll and timeout values must be positive")
        self.namespace = namespace
        self.cpu = cpu
        self.memory = memory
        self.replay_port = replay_port
        self.poll_interval_s = poll_interval_s
        self.ready_timeout_s = ready_timeout_s
        self.delete_timeout_s = delete_timeout_s
        self.reclaim_timeout_s = reclaim_timeout_s
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.context = context
        self.ssh_user = ssh_user
        self._clock: Callable[[], float] = time.monotonic
        self._sleeper: Callable[[float], None] = time.sleep
        self._prepared = False
        self._prepared_namespace: Optional[str] = None
        self._prepared_node: Optional[str] = None
        self._prepared_versions: Optional[Dict[str, Any]] = None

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
        input_text: Optional[str] = None,
        timeout_s: float = 30.0,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [*self._kubectl_base(), *args]
        result = subprocess.run(
            cmd,
            input=input_text,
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

    def _kubectl_json(self, *args: str, check: bool = True) -> Dict[str, Any]:
        result = self._kubectl(*args, "-o", "json", check=check)
        if result.returncode != 0:
            return {}
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"kubectl {' '.join(args)} returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise RuntimeError(f"kubectl {' '.join(args)} returned non-object JSON")
        return data

    def _pod_name(self, handle: LogicalHandle) -> str:
        selector = handle.meta.get("pod_selector")
        if not isinstance(selector, str) or not selector.strip():
            data = self._kubectl_json(
                "get",
                "sandbox",
                handle.meta["sandbox"],
                "-n",
                handle.meta["namespace"],
            )
            selector = (data.get("status") or {}).get("selector")
            if isinstance(selector, str) and selector.strip():
                handle.meta["pod_selector"] = selector
        if not isinstance(selector, str) or not selector.strip():
            raise RuntimeError(
                f"Sandbox {handle.identity} has no pod selector in status"
            )
        result = self._kubectl(
            "get",
            "pods",
            "-n",
            handle.meta["namespace"],
            "-l",
            selector.strip(),
            "-o",
            "jsonpath={.items[0].metadata.name}",
        )
        name = result.stdout.strip()
        if not name:
            raise RuntimeError(
                f"No backing Pod found for {handle.identity} "
                f"(selector {selector.strip()})"
            )
        handle.meta["pod"] = name
        return name

    def _wait_ready(self, sandbox_name: str) -> Dict[str, Any]:
        deadline = self._clock() + self.ready_timeout_s
        last_error = ""
        poll_cap = min(self.poll_interval_s, POLL_MAX_S)
        poll_s = min(POLL_INITIAL_S, poll_cap)
        while self._clock() < deadline:
            result = self._kubectl(
                "get",
                "sandbox",
                sandbox_name,
                "-n",
                self.namespace,
                "-o",
                "json",
                check=False,
            )
            if result.returncode == 0:
                try:
                    sandbox = json.loads(result.stdout)
                except json.JSONDecodeError as exc:
                    raise RuntimeError("Sandbox status returned invalid JSON") from exc
                conditions = (sandbox.get("status") or {}).get("conditions") or []
                if any(
                    item.get("type") == "Ready" and item.get("status") == "True"
                    for item in conditions
                ):
                    return sandbox
                failures = [
                    item
                    for item in conditions
                    if item.get("type") == "Ready" and item.get("status") == "False"
                ]
                if failures:
                    last_error = str(failures[0].get("message") or failures[0])
            else:
                last_error = result.stderr.strip()
            poll_s = sleep_backoff(
                self._sleeper,
                poll_s,
                deadline - self._clock(),
                max_s=poll_cap,
            )
        raise TimeoutError(
            f"Sandbox {sandbox_name} did not become Ready within "
            f"{self.ready_timeout_s:g}s: {last_error}"
        )

    def platform_versions(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        ver = self._kubectl("version", "-o", "json", check=False)
        if ver.returncode == 0 and ver.stdout.strip():
            try:
                data = json.loads(ver.stdout)
                out["kubernetes_server"] = (data.get("serverVersion") or {}).get("gitVersion", "")
                out["kubernetes_client"] = (data.get("clientVersion") or {}).get("gitVersion", "")
            except json.JSONDecodeError:
                out["kubernetes_raw"] = ver.stdout[:500]
        ctrl = self._kubectl(
            "get",
            "deployment",
            "agent-sandbox-controller",
            "-n",
            "agent-sandbox-system",
            "-o",
            "json",
            check=False,
        )
        if ctrl.returncode == 0 and ctrl.stdout.strip():
            try:
                doc = json.loads(ctrl.stdout)
                containers = (
                    (((doc.get("spec") or {}).get("template") or {}).get("spec") or {})
                    .get("containers")
                    or []
                )
                if containers:
                    out["agent_sandbox_controller_image"] = containers[0].get("image")
            except json.JSONDecodeError:
                pass
        return out

    def prepare(self, config: Mapping[str, Any]) -> Dict[str, Any]:
        """One-time namespace & version discovery outside the acquire timer."""
        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        self._kubectl("create", "namespace", namespace, check=False)
        from benchmark.adapters.placement import resolve_workload_node

        expected_node = resolve_workload_node(kubectl_cmd=self._kubectl_base())
        versions = self.platform_versions()
        self._prepared = True
        self._prepared_namespace = namespace
        self._prepared_node = expected_node
        self._prepared_versions = versions
        return {
            "namespace": namespace,
            "expected_node": expected_node,
            "platform_versions": versions,
        }

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        image = str(config.get("image", "")).strip()
        if not image:
            raise ValueError("an image reference is required")
        cpu, memory = resolve_cpu_memory(config, default_cpu=self.cpu, default_memory=self.memory)
        namespace = str(config.get("namespace", self.namespace))
        sandbox_name = str(config.get("sandbox_name") or f"sweperf-{uuid.uuid4().hex[:10]}")
        env = {
            "SWEPERF_DISABLE_INTERNAL_SLEEP": "1",
            **dict(config.get("container_env") or {}),
        }
        # Prefer the image ENTRYPOINT/CMD (status-API shim) unless an explicit
        # container_command or historical override is provided.
        override_command = None
        if (
            "container_command" in config
            or "use_status_api_shim" in config
            or config.get("force_container_command")
        ):
            override_command = resolve_container_command(
                {
                    **dict(config),
                    "image": image,
                    "digest_label": config.get("digest_label"),
                }
            )
        container: Dict[str, Any] = {
            "name": "agent",
            "image": image,
            "env": [
                {"name": key, "value": str(value)}
                for key, value in env.items()
            ],
            "ports": [
                {
                    "name": "replay",
                    "containerPort": self.replay_port,
                }
            ],
            "resources": {
                "requests": {"cpu": cpu, "memory": memory},
                "limits": {"cpu": cpu, "memory": memory},
            },
        }
        if override_command is not None:
            container["command"] = list(override_command)
        from benchmark.adapters.placement import (
            apply_node_selector,
            resolve_workload_node,
            verify_placement,
        )

        pod_spec: Dict[str, Any] = {
            "restartPolicy": "Never",
            "containers": [container],
        }
        if self._prepared and self._prepared_namespace == namespace and self._prepared_node:
            expected_node = self._prepared_node
            versions = dict(self._prepared_versions or {})
        else:
            expected_node = resolve_workload_node(kubectl_cmd=self._kubectl_base())
            versions = {}
        apply_node_selector(pod_spec, expected_node)
        manifest = {
            "apiVersion": "agents.x-k8s.io/v1beta1",
            "kind": "Sandbox",
            "metadata": {"name": sandbox_name, "namespace": namespace},
            "spec": {
                "operatingMode": "Running",
                "podTemplate": {"spec": pod_spec},
            },
        }
        self._kubectl(
            "apply",
            "-f",
            "-",
            "-n",
            namespace,
            input_text=json.dumps(manifest),
        )
        self.namespace = namespace
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{namespace}/{sandbox_name}",
            meta={
                "namespace": namespace,
                "sandbox": sandbox_name,
                "transport": "kubectl_exec",
                "platform_versions": versions,
                "resource_accounting_boundary": "agent_sandbox_pod_cgroup",
                "native_idle_policy": {
                    "operating_mode": "Running",
                    "auto_suspend_on_idle": False,
                    "client_transport_stateless_exec": True,
                },
            },
        )
        merge_launch_meta(
            handle.meta,
            image=image,
            command=override_command,
            cpu=cpu,
            memory=memory,
        )
        try:
            sandbox = self._wait_ready(sandbox_name)
            handle.meta["pod_selector"] = (sandbox.get("status") or {}).get("selector")
            pod_name = self._pod_name(handle)
            handle.meta["pod"] = pod_name
            place = resolve_pod_placement(
                self._kubectl_base(), namespace, pod_name
            )
            handle.meta["pod_uid"] = place.get("uid") or ""
            handle.meta["node_name"] = place.get("node_name") or ""
            handle.meta["node_ip"] = place.get("node_ip") or ""
            handle.meta["expected_node"] = expected_node
            verify_placement(
                actual_node=str(place.get("node_name") or ""),
                expected_node=expected_node,
                platform=self.name,
            )
            return handle
        except Exception:
            self.release(handle)
            raise

    def verify_trace_sha256(self, handle: LogicalHandle, expected: str) -> Dict[str, Any]:
        got = self._exec(handle, "sha256sum", "/trace.json")
        if got.returncode != 0:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": (got.stderr or got.stdout or "").strip()[:500],
                "expected": expected,
            }
        actual = (got.stdout or "").strip().split()[0] if got.stdout.strip() else ""
        return {
            "ok": actual == expected,
            "actual": actual,
            "expected": expected,
            "failure_class": "" if actual == expected else "trace_sha256_mismatch",
        }

    def _exec(self, handle: LogicalHandle, *command: str) -> subprocess.CompletedProcess[str]:
        pod = self._pod_name(handle)
        return self._kubectl(
            "exec",
            "-n",
            handle.meta["namespace"],
            pod,
            "--",
            *command,
            timeout_s=60.0,
        )

    def execute_range(
        self, handle: LogicalHandle, start_step: int, end_step: int
    ) -> JobHandle:
        if start_step < 1 or end_step < start_step:
            raise ValueError("step range must satisfy 1 <= start_step <= end_step")
        payload = json.dumps({"start_step": start_step, "end_step": end_step})
        command = (
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "-X",
            "POST",
            f"http://localhost:{self.replay_port}/execute",
            "-H",
            "Content-Type: application/json",
            "-d",
            payload,
        )
        result = self._exec(handle, "sh", "-c", " ".join(
            shlex.quote(part) for part in command
        ))
        try:
            response = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"replay submit returned invalid JSON: {result.stdout}") from exc
        job_id = response.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise RuntimeError(f"replay submit did not return a job_id: {response}")
        return JobHandle(job_id=job_id, start_step=start_step, end_step=end_step)

    def _job_summary(self, handle: LogicalHandle, job: JobHandle) -> Optional[Dict[str, Any]]:
        pod = self._pod_name(handle)
        deadline = time.monotonic() + max(2.0, self.poll_interval_s * 4)
        while True:
            logs = self._kubectl(
                "logs", "-n", handle.meta["namespace"], pod, check=False
            )
            if logs.returncode != 0:
                raise RuntimeError(f"could not read replay logs: {logs.stderr.strip()}")
            for line in reversed(logs.stdout.splitlines()):
                match = _REPLAY_SUMMARY.search(line)
                if match and match.group("job_id") == job.job_id:
                    return match.groupdict()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(self.poll_interval_s, remaining))
        return None

    def probe_first_command(self, handle: LogicalHandle, nonce: str) -> Dict[str, Any]:
        """Execute a non-mutating nonce command through Agent Sandbox's normal exec path (LC02)."""
        try:
            proc = self._exec(
                handle,
                "/bin/sh",
                "-c",
                'cd /tmp 2>/dev/null || true; printf "%s" "$1"',
                "probe",
                nonce,
            )
            return build_probe_result(
                nonce,
                exit_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                transport="kubectl_exec",
            )
        except Exception as exc:  # noqa: BLE001
            return build_probe_result(
                nonce,
                exit_code=1,
                stdout="",
                stderr=str(exc),
                transport="kubectl_exec",
            )

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        try:
            result = self._exec(
                handle,
                "sh",
                "-c",
                "curl --fail --silent --show-error "
                f"'http://localhost:{self.replay_port}/status?job_id={quote(job.job_id)}'",
            )
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "TRANSPORT_ERROR",
                "failure_class": "transport_failure",
                "error": str(exc),
            }
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"replay status returned invalid JSON: {result.stdout}") from exc
        status = str(data.get("status", "")).upper()
        if status not in {"COMPLETED", "FAILED"}:
            return data
        if "exit_code" in data and "completed_step" in data:
            summary_status = status
            result_data = data
        else:
            summary = self._job_summary(handle, job)
            if summary is None:
                return {
                    "status": "FAILED",
                    "failure_class": "replay_exit_status_unavailable",
                    "error": f"terminal job {job.job_id} has no exit-code summary in Pod logs",
                }
            summary_status = str(summary.get("status", "")).upper()
            result_data = summary
        try:
            exit_code = int(result_data["exit_code"])
            completed_step = int(result_data["completed_step"])
        except (KeyError, TypeError, ValueError):
            return {
                "status": "FAILED",
                "failure_class": "replay_exit_status_invalid",
                "error": f"terminal job {job.job_id} has invalid result fields: {result_data}",
            }
        if (
            status != "COMPLETED"
            or summary_status != "COMPLETED"
            or completed_step != job.end_step
            or exit_code != 0
        ):
            return {
                "status": "FAILED",
                "failure_class": "replay_command_failure",
                "exit_code": exit_code,
                "completed_step": completed_step,
                "expected_end_step": job.end_step,
                "error": (
                    f"job={job.job_id} replay_status={status} "
                    f"exit_code={exit_code} completed_step={completed_step}"
                ),
            }
        return {**data, "exit_code": exit_code, "completed_step": completed_step}

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        try:
            result = self._exec(
                handle,
                "sh",
                "-c",
                f"curl --fail --silent --show-error "
                f"http://localhost:{self.replay_port}/health",
            )
        except Exception as exc:  # noqa: BLE001
            return {"failure_class": "transport_failure", "error": str(exc)}
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"replay health returned invalid JSON: {result.stdout}") from exc

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        result = self._exec(handle, "python3", "-c", _WORKSPACE_READER)
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"workspace reader returned invalid JSON: {result.stdout}") from exc
        return {
            "files": data.get("files") or {},
            "path_status": data.get("path_status") or {},
            "transport_ok": True,
            "error": "",
        }

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        return self.read_workspace_detailed(handle)["files"]

    def run_in_sandbox_django_validator(self, handle: LogicalHandle) -> Dict[str, Any]:
        result = self._exec(handle, "python3", "-c", IN_SANDBOX_DJANGO_VALIDATOR)
        if result.returncode != 0:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"exec_rc={result.returncode} stderr={(result.stderr or '')[:300]}",
            }
        try:
            return json.loads(result.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"bad_json stdout={(result.stdout or '')[:300]}",
            }

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        sandbox = self._kubectl_json(
            "get", "sandbox", handle.meta["sandbox"], "-n", handle.meta["namespace"]
        )
        pod_name = handle.meta.get("pod")
        if not pod_name:
            pod_name = self._pod_name(handle)
        pod_result = self._kubectl(
            "get",
            "pod",
            str(pod_name),
            "-n",
            handle.meta["namespace"],
            "-o",
            "json",
            check=False,
        )
        if pod_result.returncode != 0:
            return {
                "sandbox": handle.identity,
                "exists": False,
                "error": pod_result.stderr.strip(),
            }
        pod = json.loads(pod_result.stdout)
        return {
            "sandbox": handle.identity,
            "exists": True,
            "pod": pod_name,
            "sandbox_conditions": (sandbox.get("status") or {}).get("conditions") or [],
            "phase": (pod.get("status") or {}).get("phase"),
            "uid": (pod.get("metadata") or {}).get("uid"),
            "node_name": (pod.get("spec") or {}).get("nodeName"),
            "container_statuses": (pod.get("status") or {}).get("containerStatuses") or [],
        }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        pod_name = str(handle.meta.get("pod") or self._pod_name(handle))
        sample = sample_native_pod_resources(
            self._kubectl_base(),
            str(handle.meta["namespace"]),
            pod_name,
            ssh_user=self.ssh_user,
        )
        if (
            "cpu_usage_seconds" not in sample
            and "memory_bytes" not in sample
            and "unavailable_reason" not in sample
        ):
            sample["unavailable_reason"] = "counters_missing"
        return sample

    def release(self, handle: LogicalHandle) -> None:
        self.release_with_reclaim(handle)

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        namespace = str(handle.meta["namespace"])
        pod_name = handle.meta.get("pod")
        if not pod_name:
            try:
                pod_name = self._pod_name(handle)
            except RuntimeError:
                pod_name = None
        uid = str(handle.meta.get("pod_uid") or "")
        node = str(handle.meta.get("node_ip") or handle.meta.get("node_name") or "")
        # Resolve placement before delete when identity is incomplete.
        if pod_name and (not uid or not node):
            place = resolve_pod_placement(self._kubectl_base(), namespace, str(pod_name))
            uid = uid or str(place.get("uid") or "")
            node = node or str(place.get("node_ip") or place.get("node_name") or "")

        deleted = self._kubectl(
            "delete",
            "sandbox",
            handle.meta["sandbox"],
            "-n",
            namespace,
            "--wait=true",
            f"--timeout={int(self.delete_timeout_s)}s",
            check=False,
            timeout_s=self.delete_timeout_s + 10,
        )
        logical_deleted = deleted.returncode == 0 or kubectl_not_found(deleted)
        result: Dict[str, Any] = {
            "logical_deleted": logical_deleted,
            "pod_reclaimed": None,
            "physically_reclaimed": None,
            "pod": pod_name,
            "uid": uid,
            "node": node,
        }
        if not logical_deleted:
            result["error"] = "sandbox_delete_api_failure"
            result["unavailable_reason"] = "delete_api_or_transport_failure"
            result["delete_stderr"] = (deleted.stderr or "")[:300]
            return result
        logical_ns = mono_ns_from_clock(self._clock)
        result["logical_deleted_t_mono_ns"] = logical_ns
        result["logical_deleted_t_mono"] = logical_ns / 1_000_000_000.0

        pod_gone = False
        if pod_name:
            deadline = self._clock() + self.reclaim_timeout_s
            last_get_error = ""
            poll_cap = min(self.poll_interval_s, POLL_MAX_S)
            poll_s = min(POLL_INITIAL_S, poll_cap)
            while self._clock() < deadline:
                pod = self._kubectl(
                    "get",
                    "pod",
                    str(pod_name),
                    "-n",
                    namespace,
                    check=False,
                )
                if kubectl_not_found(pod):
                    pod_gone = True
                    break
                if pod.returncode != 0:
                    last_get_error = (pod.stderr or pod.stdout or "").strip()[:300]
                poll_s = sleep_backoff(
                    self._sleeper,
                    poll_s,
                    deadline - self._clock(),
                    max_s=poll_cap,
                )
            result["pod_reclaimed"] = pod_gone
            if not pod_gone:
                result["physically_reclaimed"] = False
                result["error"] = (
                    last_get_error or f"Pod {pod_name} still exists after deletion timeout"
                )
                return result
        else:
            result["unavailable_reason"] = "pod_identity_unavailable"
            return result

        # Pod NotFound is necessary but not sufficient for physical reclaim.
        if not uid or not node:
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "missing_node_or_uid_for_cgroup_check"
            return result

        probe = probe_pod_cgroup_reclaim(node, uid, ssh_user=self.ssh_user)
        result["physically_reclaimed"] = probe.get("physically_reclaimed")
        result["cgroup_present"] = probe.get("cgroup_present")
        if probe.get("physically_reclaimed") is True:
            reclaim_ns = mono_ns_from_clock(self._clock)
            result["reclaim_confirmed_t_mono_ns"] = reclaim_ns
            result["reclaim_confirmed_t_mono"] = reclaim_ns / 1_000_000_000.0
        if probe.get("unavailable_reason"):
            result["unavailable_reason"] = probe["unavailable_reason"]
        if probe.get("probe_stderr"):
            result["probe_stderr"] = probe["probe_stderr"]
        if probe.get("cgroup_path"):
            result["cgroup_path"] = probe["cgroup_path"]
        return result
