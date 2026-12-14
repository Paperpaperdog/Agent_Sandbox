"""Native Kubernetes Pod adapter for Scenario A.

Requires a Ready cluster, kubectl, and a pullable SWE-perf image (digest-pinned
or explicitly labeled mirror/regen). Fails closed when prerequisites are missing.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import quote, urljoin
from urllib.request import urlopen

from benchmark.adapters.base import JobHandle, LogicalHandle
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    merge_launch_meta,
    resolve_container_command,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import (
    probe_pod_cgroup_reclaim,
    sample_native_pod_resources,
)
from benchmark.verifiers.django_11099 import IN_SANDBOX_DJANGO_VALIDATOR
from benchmark.workloads.sweperf.client import execute_range, health


PINNED_IMAGE = (
    "us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@"
    "sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea"
)
DEFAULT_REGEN_IMAGE = (
    "10.158.4.1:5000/scenario-a/sweperf-django-11099@"
    "sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"
)

WORKSPACE_PATHS = [
    "edit_file.py",
    "reproduce_issue.py",
    "django/contrib/auth/validators.py",
]

class NativePodAdapter:
    name = "native_pod"

    def __init__(
        self,
        namespace: str = "scenario-a",
        image: str = DEFAULT_REGEN_IMAGE,
        kubeconfig: Optional[str] = None,
        context: Optional[str] = None,
        local_port: int = 18080,
        cpu: str = "2",
        memory: str = "4Gi",
        digest_label: str = "not_digest_verified_path_c_regen",
        enable_readiness_probe: bool = False,
        ssh_user: str = "root",
        reclaim_timeout_s: float = 120.0,
    ) -> None:
        self.namespace = namespace
        self.image = image
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.context = context
        self.local_port = local_port
        self.cpu = cpu
        self.memory = memory
        self.digest_label = digest_label
        self.enable_readiness_probe = enable_readiness_probe
        self.ssh_user = ssh_user
        self.reclaim_timeout_s = reclaim_timeout_s
        self._pf: Optional[subprocess.Popen[str]] = None
        self._pod_name = ""
        self._clock = time.monotonic

    def _cmd(self, *args: str) -> List[str]:
        cmd = ["kubectl"]
        if self.kubeconfig:
            cmd += ["--kubeconfig", self.kubeconfig]
        if self.context:
            cmd += ["--context", self.context]
        cmd.extend(args)
        return cmd

    def _kubectl(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(self._cmd(*args), check=check, capture_output=True, text=True)

    def _require_tools(self) -> None:
        if subprocess.run(["bash", "-lc", "command -v kubectl"], capture_output=True).returncode != 0:
            raise RuntimeError("kubectl not found; Native Pod adapter needs a configured Kubernetes client")

    def platform_versions(self) -> Dict[str, str]:
        out: Dict[str, str] = {"adapter": self.name, "digest_label": self.digest_label}
        ver = self._kubectl("version", "-o", "json", check=False)
        if ver.returncode == 0:
            try:
                data = json.loads(ver.stdout)
                out["kubernetes_server"] = data.get("serverVersion", {}).get("gitVersion", "")
                out["kubernetes_client"] = data.get("clientVersion", {}).get("gitVersion", "")
            except json.JSONDecodeError:
                out["kubernetes_raw"] = ver.stdout[:500]
        return out

    def _transport_up(self) -> bool:
        return self._pf is not None and self._pf.poll() is None

    def _start_port_forward(self, namespace: str, name: str, *, wait_health: bool = True) -> Dict[str, float]:
        """Start port-forward. Timing uses monotonic clock."""
        timing = {"proxy_establish_s": 0.0, "health_s": 0.0}
        t0 = self._clock()
        self._stop_port_forward()
        self._pf = subprocess.Popen(
            self._cmd("port-forward", "-n", namespace, f"pod/{name}", f"{self.local_port}:80"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        timing["proxy_establish_s"] = self._clock() - t0
        if not wait_health:
            return timing
        t_h = self._clock()
        deadline = self._clock() + 60
        last_err = ""
        while self._clock() < deadline:
            try:
                health(f"http://127.0.0.1:{self.local_port}")
                timing["health_s"] = self._clock() - t_h
                return timing
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
                time.sleep(0.5)
        raise RuntimeError(f"port-forward /health not reachable: {last_err}")

    def _stop_port_forward(self) -> None:
        if self._pf is not None:
            self._pf.terminate()
            try:
                self._pf.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self._pf.kill()
            self._pf = None

    def pause_transport(self) -> None:
        """Drop port-forward during idle gaps (no client keepalive)."""
        self._stop_port_forward()

    def ensure_transport(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Lazy port-forward + health; used as first post-idle interaction cost."""
        if self._transport_up():
            t0 = self._clock()
            try:
                health(handle.meta["base_url"])
                return {
                    "already_up": True,
                    "proxy_establish_s": 0.0,
                    "health_s": self._clock() - t0,
                }
            except Exception:
                self._stop_port_forward()
        namespace = str(handle.meta.get("namespace") or self.namespace)
        pod = str(handle.meta.get("pod") or self._pod_name)
        timing = self._start_port_forward(namespace, pod, wait_health=True)
        handle.meta["base_url"] = f"http://127.0.0.1:{self.local_port}"
        return {"already_up": False, **timing}

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        self._require_tools()
        image = str(config.get("image", self.image))
        name = str(config.get("pod_name", f"sweperf-{uuid.uuid4().hex[:8]}"))
        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        self._pod_name = name
        self.local_port = int(config.get("local_port", self.local_port))
        cpu, memory = resolve_cpu_memory(config, default_cpu=self.cpu, default_memory=self.memory)
        self.cpu, self.memory = cpu, memory
        enable_probe = bool(config.get("enable_readiness_probe", self.enable_readiness_probe))
        launch_cfg = {
            **dict(config),
            "image": image,
            "digest_label": config.get("digest_label", self.digest_label),
        }
        command = resolve_container_command(launch_cfg)

        self._kubectl("create", "namespace", namespace, check=False)
        container: Dict[str, Any] = {
            "name": "sweperf",
            "image": image,
            "imagePullPolicy": "IfNotPresent",
            "command": list(command),
            "env": [
                {"name": "SWEPERF_DISABLE_INTERNAL_SLEEP", "value": "1"},
                {"name": "PORT", "value": "80"},
            ],
            "ports": [{"containerPort": 80, "name": "replay"}],
            "resources": {
                "requests": {"cpu": cpu, "memory": memory},
                "limits": {"cpu": cpu, "memory": memory},
            },
        }
        if enable_probe:
            container["readinessProbe"] = {
                "httpGet": {"path": "/health", "port": 80},
                "initialDelaySeconds": 3,
                "periodSeconds": 2,
            }
        from benchmark.adapters.placement import (
            apply_node_selector,
            resolve_workload_node,
            verify_placement,
        )

        pod_spec: Dict[str, Any] = {
            "restartPolicy": "Never",
            "containers": [container],
        }
        expected_node = resolve_workload_node(kubectl_cmd=self._cmd())
        apply_node_selector(pod_spec, expected_node)
        pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "labels": {
                    "app": "scenario-a-sweperf",
                    "scenario-a.digest-label": self.digest_label,
                },
            },
            "spec": pod_spec,
        }
        apply = subprocess.run(
            self._cmd("apply", "-f", "-"),
            input=json.dumps(pod),
            capture_output=True,
            text=True,
            check=False,
        )
        if apply.returncode != 0:
            raise RuntimeError(f"kubectl apply failed: {apply.stderr.strip()}")

        deadline = self._clock() + int(config.get("ready_timeout_s", 300))
        while self._clock() < deadline:
            got = self._kubectl(
                "get", "pod", name, "-n", namespace, "-o", "jsonpath={.status.phase}", check=False
            )
            if got.stdout.strip() == "Running":
                break
            time.sleep(2)
        else:
            describe = self._kubectl("describe", "pod", name, "-n", namespace, check=False)
            raise RuntimeError(f"pod not Running before timeout\n{describe.stdout}\n{describe.stderr}")

        uid = self._kubectl(
            "get", "pod", name, "-n", namespace, "-o", "jsonpath={.metadata.uid}", check=False
        ).stdout.strip()
        node = self._kubectl(
            "get", "pod", name, "-n", namespace, "-o", "jsonpath={.spec.nodeName}", check=False
        ).stdout.strip()
        verify_placement(
            actual_node=node, expected_node=expected_node, platform=self.name
        )

        timing = self._start_port_forward(namespace, name)
        base = f"http://127.0.0.1:{self.local_port}"
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{namespace}/{name}",
            meta={
                "namespace": namespace,
                "pod": name,
                "pod_uid": uid,
                "node_name": node,
                "expected_node": expected_node,
                "base_url": base,
                "transport": "kubectl_port_forward",
                "digest_label": self.digest_label,
                "readiness_probe_enabled": enable_probe,
                "native_idle_policy": {
                    "readiness_probe": enable_probe,
                    "restart_policy": "Never",
                    "client_transport_paused_during_idle": True,
                    "no_explicit_suspend": True,
                },
                "platform_versions": self.platform_versions(),
                "acquire_transport_timing": timing,
            },
        )
        merge_launch_meta(
            handle.meta,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
        )
        try:
            handle.meta["health"] = health(base)
        except Exception as exc:  # noqa: BLE001
            self.release(handle)
            raise RuntimeError(f"replay /health not reachable via port-forward: {exc}") from exc
        return handle

    def verify_trace_sha256(self, handle: LogicalHandle, expected: str) -> Dict[str, Any]:
        namespace = str(handle.meta.get("namespace", self.namespace))
        pod = str(handle.meta.get("pod") or self._pod_name)
        got = self._kubectl(
            "exec",
            "-n",
            namespace,
            pod,
            "--",
            "sha256sum",
            "/trace.json",
            check=False,
        )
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

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        try:
            resp = execute_range(handle.meta["base_url"], start_step, end_step)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"transport_or_replay_submit_failure: {exc}") from exc
        job_id = resp.get("job_id")
        if not job_id:
            raise RuntimeError(f"execute did not return job_id: {resp}")
        return JobHandle(job_id=str(job_id), start_step=start_step, end_step=end_step)

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        url = urljoin(handle.meta["base_url"].rstrip("/") + "/", f"status?job_id={quote(job.job_id)}")
        try:
            with urlopen(url, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            return {"status": "FAILED", "failure_class": "transport_failure", "error": str(exc)}

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        try:
            return health(handle.meta["base_url"])
        except Exception as exc:  # noqa: BLE001
            return {"status": "DOWN", "failure_class": "transport_failure", "error": str(exc)}

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        namespace = str(handle.meta.get("namespace") or self.namespace)
        pod = str(handle.meta.get("pod") or "")
        raw = self._kubectl("get", "pod", pod, "-n", namespace, "-o", "json", check=False)
        if raw.returncode != 0:
            return {
                "exists": False,
                "error": (raw.stderr or raw.stdout)[:500],
                "pod": pod,
                "namespace": namespace,
            }
        data = json.loads(raw.stdout)
        status = data.get("status") or {}
        return {
            "exists": True,
            "pod": pod,
            "namespace": namespace,
            "uid": (data.get("metadata") or {}).get("uid"),
            "phase": status.get("phase"),
            "node_name": (data.get("spec") or {}).get("nodeName"),
            "pod_ip": status.get("podIP"),
            "container_statuses": [
                {
                    "name": c.get("name"),
                    "ready": c.get("ready"),
                    "started": c.get("started"),
                    "state": next(iter((c.get("state") or {}).keys()), None),
                    "restart_count": c.get("restartCount"),
                }
                for c in status.get("containerStatuses") or []
            ],
            "native_idle_policy": handle.meta.get("native_idle_policy"),
        }

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        namespace = handle.meta["namespace"]
        pod = handle.meta["pod"]
        out: Dict[str, str] = {}
        path_status: Dict[str, str] = {}
        transport_ok = True
        errors: List[str] = []
        for rel in WORKSPACE_PATHS:
            proc = self._kubectl(
                "exec",
                "-n",
                str(namespace),
                str(pod),
                "--",
                "bash",
                "-lc",
                f'if [ -f /testbed/{rel} ]; then cat /testbed/{rel}; else exit 2; fi',
                check=False,
            )
            if proc.returncode == 0:
                out[rel] = proc.stdout
                path_status[rel] = "present"
            elif proc.returncode == 2:
                path_status[rel] = "missing"
            else:
                path_status[rel] = "transport_failure"
                transport_ok = False
                errors.append(f"{rel}:rc={proc.returncode}:{(proc.stderr or '')[:200]}")
        return {
            "files": out,
            "path_status": path_status,
            "transport_ok": transport_ok,
            "error": "; ".join(errors) if errors else "",
        }

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        return self.read_workspace_detailed(handle)["files"]

    def exec_python(self, handle: LogicalHandle, code: str) -> subprocess.CompletedProcess[str]:
        namespace = handle.meta["namespace"]
        pod = handle.meta["pod"]
        return self._kubectl(
            "exec",
            "-n",
            str(namespace),
            str(pod),
            "--",
            "bash",
            "-lc",
            "python3 - <<'PY'\n" + code + "\nPY",
            check=False,
        )

    def run_in_sandbox_django_validator(self, handle: LogicalHandle) -> Dict[str, Any]:
        proc = self.exec_python(handle, IN_SANDBOX_DJANGO_VALIDATOR)
        if proc.returncode != 0:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"exec_rc={proc.returncode} stderr={(proc.stderr or '')[:300]}",
            }
        try:
            return json.loads(proc.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"bad_json stdout={(proc.stdout or '')[:300]}",
            }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        namespace = str(handle.meta.get("namespace", self.namespace))
        pod = str(handle.meta.get("pod") or "")
        if not pod:
            return {"unavailable_reason": "no_pod"}
        sample = sample_native_pod_resources(self._cmd(), namespace, pod, ssh_user=self.ssh_user)
        # Keep lifecycle fields even when counters unavailable.
        life = self.observe_lifecycle(handle)
        sample["lifecycle"] = {
            "phase": life.get("phase"),
            "uid": life.get("uid"),
            "node_name": life.get("node_name"),
        }
        if "cpu_usage_seconds" not in sample and "unavailable_reason" not in sample:
            sample["unavailable_reason"] = "counters_missing"
        return sample

    def release(self, handle: LogicalHandle) -> None:
        self.release_with_reclaim(handle)

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        self._stop_port_forward()
        namespace = str(handle.meta.get("namespace", self.namespace))
        pod = handle.meta.get("pod")
        uid = str(handle.meta.get("pod_uid") or "")
        node = str(handle.meta.get("node_name") or "")
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "pod": pod,
            "uid": uid,
        }
        if not pod:
            return result
        delete = self._kubectl(
            "delete", "pod", str(pod), "-n", namespace, "--wait=false", check=False
        )
        result["delete_rc"] = delete.returncode
        result["delete_stderr"] = (delete.stderr or "")[:300]
        if delete.returncode != 0 and not kubectl_not_found(delete):
            result["error"] = "pod_delete_api_failure"
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "delete_api_or_transport_failure"
            return result
        # Wait until API object is NotFound — never treat other errors as gone.
        deadline = self._clock() + self.reclaim_timeout_s
        gone = False
        last_get_error = ""
        while self._clock() < deadline:
            got = self._kubectl("get", "pod", str(pod), "-n", namespace, check=False)
            if kubectl_not_found(got):
                gone = True
                break
            if got.returncode != 0:
                last_get_error = (got.stderr or got.stdout or "").strip()[:300]
                result["unavailable_reason"] = "get_api_or_transport_failure"
                result["get_stderr"] = last_get_error
                # Do not claim deletion; keep polling until timeout.
            time.sleep(1)
        result["logical_deleted"] = gone
        if gone and uid and node:
            # Tri-state probe: SSH failure must not look like successful reclaim.
            probe = probe_pod_cgroup_reclaim(node, uid, ssh_user=self.ssh_user)
            result["physically_reclaimed"] = probe.get("physically_reclaimed")
            result["cgroup_present"] = probe.get("cgroup_present")
            if probe.get("unavailable_reason"):
                result["unavailable_reason"] = probe["unavailable_reason"]
            if probe.get("probe_stderr"):
                result["probe_stderr"] = probe["probe_stderr"]
            if probe.get("cgroup_path"):
                result["cgroup_path"] = probe["cgroup_path"]
        elif gone:
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "missing_node_or_uid_for_cgroup_check"
        else:
            result["physically_reclaimed"] = False
            result["error"] = last_get_error or "pod_still_present_after_timeout"
        return result
