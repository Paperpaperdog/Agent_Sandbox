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
    ) -> None:
        self.namespace = namespace
        self.image = image
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.context = context
        self.local_port = local_port
        self.cpu = cpu
        self.memory = memory
        self.digest_label = digest_label
        # Default off for Scenario A idle observation: kubelet readiness probes
        # would otherwise GET /health every few seconds during "idle".
        self.enable_readiness_probe = enable_readiness_probe
        self._pf: Optional[subprocess.Popen[str]] = None
        self._pod_name = ""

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

    def _start_port_forward(self, namespace: str, name: str) -> None:
        self._stop_port_forward()
        self._pf = subprocess.Popen(
            self._cmd("port-forward", "-n", namespace, f"pod/{name}", f"{self.local_port}:80"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        deadline = time.time() + 60
        last_err = ""
        while time.time() < deadline:
            try:
                health(f"http://127.0.0.1:{self.local_port}")
                return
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

    def resume_transport(self) -> None:
        if not self._pod_name:
            raise RuntimeError("resume_transport without acquired pod")
        self._start_port_forward(self.namespace, self._pod_name)

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        self._require_tools()
        image = str(config.get("image", self.image))
        name = str(config.get("pod_name", f"sweperf-{uuid.uuid4().hex[:8]}"))
        namespace = str(config.get("namespace", self.namespace))
        self.namespace = namespace
        self._pod_name = name
        self.local_port = int(config.get("local_port", self.local_port))
        cpu = str(config.get("cpu", self.cpu))
        memory = str(config.get("memory", self.memory))
        enable_probe = bool(config.get("enable_readiness_probe", self.enable_readiness_probe))

        self._kubectl("create", "namespace", namespace, check=False)
        container: Dict[str, Any] = {
            "name": "sweperf",
            "image": image,
            "imagePullPolicy": "IfNotPresent",
            "command": ["python3", "/replay.py", "/trace.json"],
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
            "spec": {"restartPolicy": "Never", "containers": [container]},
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

        deadline = time.time() + int(config.get("ready_timeout_s", 300))
        while time.time() < deadline:
            got = self._kubectl(
                "get", "pod", name, "-n", namespace, "-o", "jsonpath={.status.phase}", check=False
            )
            if got.stdout.strip() == "Running":
                break
            time.sleep(2)
        else:
            describe = self._kubectl("describe", "pod", name, "-n", namespace, check=False)
            raise RuntimeError(f"pod not Running before timeout\n{describe.stdout}\n{describe.stderr}")

        self._start_port_forward(namespace, name)
        base = f"http://127.0.0.1:{self.local_port}"
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{namespace}/{name}",
            meta={
                "namespace": namespace,
                "pod": name,
                "image": image,
                "base_url": base,
                "transport": "kubectl_port_forward",
                "digest_label": self.digest_label,
                "readiness_probe_enabled": enable_probe,
                "platform_versions": self.platform_versions(),
            },
        )
        try:
            handle.meta["health"] = health(base)
        except Exception as exc:  # noqa: BLE001
            self.release(handle)
            raise RuntimeError(f"replay /health not reachable via port-forward: {exc}") from exc
        return handle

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

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        namespace = handle.meta["namespace"]
        pod = handle.meta["pod"]
        out: Dict[str, str] = {}
        for rel in WORKSPACE_PATHS:
            proc = self._kubectl(
                "exec",
                "-n",
                namespace,
                pod,
                "--",
                "bash",
                "-lc",
                f'if [ -f /testbed/{rel} ]; then cat /testbed/{rel}; else exit 2; fi',
                check=False,
            )
            if proc.returncode == 0:
                out[rel] = proc.stdout
        return out

    def exec_python(self, handle: LogicalHandle, code: str) -> subprocess.CompletedProcess[str]:
        namespace = handle.meta["namespace"]
        pod = handle.meta["pod"]
        return self._kubectl(
            "exec",
            "-n",
            namespace,
            pod,
            "--",
            "bash",
            "-lc",
            "python3 - <<'PY'\n" + code + "\nPY",
            check=False,
        )

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        namespace = handle.meta.get("namespace", self.namespace)
        pod = handle.meta.get("pod")
        if not pod:
            return {}
        top = self._kubectl("top", "pod", str(pod), "-n", str(namespace), "--no-headers", check=False)
        raw = self._kubectl("get", "pod", str(pod), "-n", str(namespace), "-o", "json", check=False)
        phase = ""
        if raw.returncode == 0:
            try:
                phase = json.loads(raw.stdout).get("status", {}).get("phase", "")
            except json.JSONDecodeError:
                phase = ""
        return {
            "kubectl_top": top.stdout.strip() if top.returncode == 0 else top.stderr.strip()[:500],
            "pod_phase": phase,
        }

    def release(self, handle: LogicalHandle) -> None:
        self._stop_port_forward()
        namespace = handle.meta.get("namespace", self.namespace)
        pod = handle.meta.get("pod")
        if pod:
            self._kubectl("delete", "pod", str(pod), "-n", str(namespace), "--wait=false", check=False)
