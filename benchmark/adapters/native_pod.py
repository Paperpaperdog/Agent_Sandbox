"""Native Kubernetes Pod adapter for Scenario A.

Requires a Ready cluster, kubectl, and a pullable SWE-perf image (digest-pinned
or explicitly labeled mirror). Fails closed when prerequisites are missing.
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


DEFAULT_IMAGE = (
    "us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@"
    "sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea"
)


class NativePodAdapter:
    name = "native_pod"

    def __init__(
        self,
        namespace: str = "scenario-a",
        image: str = DEFAULT_IMAGE,
        kubeconfig: Optional[str] = None,
        context: Optional[str] = None,
        local_port: int = 18080,
        cpu: str = "2",
        memory: str = "4Gi",
    ) -> None:
        self.namespace = namespace
        self.image = image
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.context = context
        self.local_port = local_port
        self.cpu = cpu
        self.memory = memory
        self._pf: Optional[subprocess.Popen[str]] = None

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

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        self._require_tools()
        image = str(config.get("image", self.image))
        name = str(config.get("pod_name", f"sweperf-{uuid.uuid4().hex[:8]}"))
        namespace = str(config.get("namespace", self.namespace))

        self._kubectl("create", "namespace", namespace, check=False)
        pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {
                "name": name,
                "namespace": namespace,
                "labels": {"app": "scenario-a-sweperf"},
            },
            "spec": {
                "restartPolicy": "Never",
                "containers": [
                    {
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
                            "requests": {"cpu": self.cpu, "memory": self.memory},
                            "limits": {"cpu": self.cpu, "memory": self.memory},
                        },
                        "readinessProbe": {
                            "httpGet": {"path": "/health", "port": 80},
                            "initialDelaySeconds": 3,
                            "periodSeconds": 2,
                        },
                    }
                ],
            },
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

        # Port-forward is a transport aid only; do not use it during idle gaps.
        self._pf = subprocess.Popen(
            self._cmd("port-forward", "-n", namespace, f"pod/{name}", f"{self.local_port}:80"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        time.sleep(2)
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
            },
        )
        try:
            handle.meta["health"] = health(base)
        except Exception as exc:  # noqa: BLE001
            self.release(handle)
            raise RuntimeError(f"replay /health not reachable via port-forward: {exc}") from exc
        return handle

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        resp = execute_range(handle.meta["base_url"], start_step, end_step)
        job_id = resp.get("job_id")
        if not job_id:
            raise RuntimeError(f"execute did not return job_id: {resp}")
        return JobHandle(job_id=str(job_id), start_step=start_step, end_step=end_step)

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        url = urljoin(handle.meta["base_url"].rstrip("/") + "/", f"status?job_id={quote(job.job_id)}")
        with urlopen(url, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        return health(handle.meta["base_url"])

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        namespace = handle.meta["namespace"]
        pod = handle.meta["pod"]
        paths = [
            "edit_file.py",
            "reproduce_issue.py",
            "django/contrib/auth/validators.py",
        ]
        out: Dict[str, str] = {}
        for rel in paths:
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

    def release(self, handle: LogicalHandle) -> None:
        if self._pf is not None:
            self._pf.terminate()
            try:
                self._pf.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self._pf.kill()
            self._pf = None
        namespace = handle.meta.get("namespace", self.namespace)
        pod = handle.meta.get("pod")
        if pod:
            self._kubectl("delete", "pod", str(pod), "-n", str(namespace), "--wait=false", check=False)
