"""Agent Substrate adapter for Scenario A.

Validated operations on Grid'5000:
  kubectl-ate create/resume/suspend/proxy/delete actor
  SWE-perf HTTP replay via local proxy
  workspace inspection via runsc exec on the assigned worker node

Default image is the Path C regen digest, labeled not_digest_verified.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple
from urllib.error import HTTPError
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

from benchmark.adapters.base import (
    POLL_INITIAL_S,
    JobHandle,
    LogicalHandle,
    build_probe_result,
    mono_ns_from_clock,
    parse_cpu_millicores,
    parse_memory_bytes,
    sleep_backoff,
)
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    merge_launch_meta,
    resolve_container_command,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import sample_native_pod_resources, ssh_bash
from benchmark.verifiers.django_11099 import IN_SANDBOX_DJANGO_VALIDATOR
from benchmark.workloads.sweperf.client import execute_range, health


DEFAULT_REGEN_IMAGE = (
    "10.158.4.1:5000/scenario-a/sweperf-django-11099@"
    "sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"
)

WORKSPACE_PATHS = [
    "edit_file.py",
    "reproduce_issue.py",
    "django/contrib/auth/validators.py",
]


def actor_runsc_root(actor_uid: str) -> str:
    """Host path to the gVisor/runsc root for an Actor UID."""
    return f"/var/lib/ate/actors/{actor_uid}/runsc-state"


def actor_runsc_bin(actor_uid: str) -> str:
    """Preferred host path to the Actor-bundled runsc binary."""
    return f"/var/lib/ate/actors/{actor_uid}/sandbox-assets/gvisor/runsc"


def build_runsc_resolve_bash(actor_uid: str) -> str:
    """Bash fragment that sets ROOT/RUNSC or exits 3 when assets are missing.

    All Substrate runsc callers must use this resolver so verify_trace_sha256,
    workspace inspection, and in-sandbox validators share one binary/root.
    """
    root = actor_runsc_root(actor_uid)
    runsc = actor_runsc_bin(actor_uid)
    return f"""ROOT={root}
RUNSC={runsc}
if [[ ! -x "$RUNSC" ]]; then
  RUNSC=$(ls /var/lib/ate/actors/{actor_uid}/sandbox-assets/gvisor/runsc 2>/dev/null || true)
fi
if [[ ! -d "$ROOT" || ! -x "$RUNSC" ]]; then
  echo "missing_runsc_or_root root=$ROOT runsc=$RUNSC" >&2
  ls -la /var/lib/ate/actors/{actor_uid} >&2 || true
  exit 3
fi
"""


# Confirmed on live gVisor/ATE: exec prints stdout then exits 128 with this message.
RUNSC_EXIT_128_SANDBOX_NOT_RUNNING = "sandbox is not running"


def build_runsc_trace_verify_bash(actor_uid: str) -> str:
    """Remote bash that sha256sums /trace.json via Actor-bundled runsc.

    Accepts exit 0, or the confirmed exit-128 + \"sandbox is not running\" quirk
    when stdout is a well-formed ``<64-hex>  /trace.json`` line. Any other
    non-zero exit, empty/malformed stdout, or unexpected stderr is rejected.
    Emits ``RUNSC_DIAG rc=... err=...`` on stderr for diagnostics.
    """
    return f"""set -euo pipefail
{build_runsc_resolve_bash(actor_uid)}
ERR=$(mktemp)
set +e
CONTENT=$("$RUNSC" --root="$ROOT" exec django sha256sum /trace.json 2>"$ERR")
rc=$?
set -e
ERRTXT=$(tr '\\n' ' ' <"$ERR" | sed 's/[[:space:]]\\+/ /g')
rm -f "$ERR"
CONTENT=$(printf '%s' "$CONTENT" | tr -d '\\r')
LINE=$(printf '%s\\n' "$CONTENT" | head -n1 | sed 's/[[:space:]]\\+$//')
echo "RUNSC_DIAG rc=$rc err=$ERRTXT" >&2
if [[ "$LINE" =~ ^[0-9a-fA-F]{{64}}[[:space:]]+/trace\\.json$ ]]; then
  if [[ $rc -eq 0 ]]; then
    printf '%s\\n' "$LINE"
    exit 0
  fi
  if [[ $rc -eq 128 && "$ERRTXT" == *"{RUNSC_EXIT_128_SANDBOX_NOT_RUNNING}"* ]]; then
    printf '%s\\n' "$LINE"
    exit 0
  fi
fi
echo "runsc_trace_sha_failed rc=$rc err=$ERRTXT root=$ROOT runsc=$RUNSC content=$(printf '%s' "$LINE" | head -c 120)" >&2
if [[ $rc -ne 0 ]]; then
  exit "$rc"
fi
exit 2
"""


class SubstrateAdapter:
    name = "substrate"

    def __init__(
        self,
        atespace: str = "scenario-a-sweperf",
        template_name: str = "sweperf-django-11099",
        worker_pool: str = "sweperf",
        image: str = DEFAULT_REGEN_IMAGE,
        local_port: int = 18081,
        kubectl_ate: str = "kubectl-ate",
        kubeconfig: Optional[str] = None,
        digest_label: str = "not_digest_verified_path_c_regen",
        ssh_user: str = "root",
        allow_auto_resume_sandbox: bool = False,
        reclaim_timeout_s: float = 180.0,
        probe_actor_sandbox_cgroup: Optional[bool] = None,
        worker_image: Optional[str] = None,
        cpu: str = "2",
        memory: str = "4Gi",
    ) -> None:
        self.atespace = atespace
        self.template_name = template_name
        self.worker_pool = worker_pool
        self.image = image
        self.local_port = local_port
        self.kubectl_ate = kubectl_ate
        self.kubeconfig = kubeconfig or os.environ.get("KUBECONFIG")
        self.digest_label = digest_label
        self.ssh_user = ssh_user
        self.worker_image = worker_image or os.environ.get("SUBSTRATE_WORKER_IMAGE") or None
        self.cpu = cpu
        self.memory = memory
        # Native-idle experiments must not silently resume actors during verify.
        self.allow_auto_resume_sandbox = allow_auto_resume_sandbox
        self.reclaim_timeout_s = reclaim_timeout_s
        # Opt-in only: actor-leaf cgroup is diagnostic and must not perturb
        # native-idle worker-pod campaign integrals (Dec 13: 138 bash-less fails).
        if probe_actor_sandbox_cgroup is None:
            env_flag = (os.environ.get("SUBSTRATE_ACTOR_CGROUP_PROBE") or "").strip().lower()
            probe_actor_sandbox_cgroup = env_flag in {"1", "true", "yes", "on"}
        self.probe_actor_sandbox_cgroup = bool(probe_actor_sandbox_cgroup)
        self._proxy: Optional[subprocess.Popen[str]] = None
        self._actor_name = ""
        self._clock: Callable[[], float] = time.monotonic
        self._sleeper: Callable[[float], None] = time.sleep
        self._prepared = False
        self._prepared_key: Optional[Tuple[Any, ...]] = None
        self._prepared_versions: Optional[Dict[str, Any]] = None

    def _env(self) -> Dict[str, str]:
        env = os.environ.copy()
        if self.kubeconfig:
            env["KUBECONFIG"] = self.kubeconfig
        return env

    def _kubectl_cmd(self, *args: str) -> list[str]:
        cmd = ["kubectl"]
        if self.kubeconfig:
            cmd += ["--kubeconfig", self.kubeconfig]
        cmd.extend(args)
        return cmd

    def _ate(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.kubectl_ate, *args],
            check=check,
            capture_output=True,
            text=True,
            env=self._env(),
        )

    def _kubectl(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            self._kubectl_cmd(*args),
            check=check,
            capture_output=True,
            text=True,
            env=self._env(),
        )

    def _kubectl_apply(self, obj: Mapping[str, Any]) -> None:
        proc = subprocess.run(
            self._kubectl_cmd("apply", "-f", "-"),
            input=json.dumps(obj),
            capture_output=True,
            text=True,
            check=False,
            env=self._env(),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"kubectl apply failed: {proc.stderr.strip()}")

    def _require_tools(self) -> None:
        for tool in ("kubectl", self.kubectl_ate, "ssh"):
            if subprocess.run(["bash", "-lc", f"command -v {tool}"], capture_output=True).returncode != 0:
                raise RuntimeError(f"{tool} not found")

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
        # Prefer the actual Substrate source pin. Do not call unsupported
        # `kubectl-ate version` (it is not a reliable provenance source).
        pin = (
            (os.environ.get("SUBSTRATE_EXPECTED_COMMIT") or "").strip()
            or (os.environ.get("SUBSTRATE_PIN") or "").strip()
        )
        commit_file = (os.environ.get("SUBSTRATE_COMMIT_FILE") or "").strip()
        if not commit_file:
            repo_root = (os.environ.get("SUBSTRATE_REPO_ROOT") or "").strip()
            if repo_root:
                commit_file = str(
                    Path(repo_root) / "deploy" / "substrate" / ".state" / "substrate-commit.txt"
                )
        if commit_file:
            try:
                text = Path(commit_file).read_text().strip()
                if text:
                    out["substrate_source_commit"] = text.splitlines()[0].strip()
            except OSError as exc:
                out["substrate_commit_file_error"] = str(exc)[:200]
        if pin:
            out["substrate_expected_commit"] = pin
            if "substrate_source_commit" not in out:
                out["substrate_source_commit"] = pin
        which = subprocess.run(
            ["bash", "-lc", f"command -v {self.kubectl_ate}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if which.returncode == 0:
            out["kubectl_ate_path"] = (which.stdout or "").strip()[:300]
        return out

    def _ensure_pool_and_template(
        self,
        image: str,
        command: list[str],
        *,
        cpu: str = "2",
        memory: str = "4Gi",
        worker_image: Optional[str] = None,
    ) -> None:
        self._kubectl("create", "namespace", self.atespace, check=False)
        self._ate("create", "atespace", self.atespace, check=False)

        worker_img = (worker_image or self.worker_image or "").strip()
        if not worker_img:
            worker_img = self._kubectl(
                "get",
                "workerpool",
                "counter",
                "-n",
                "ate-demo-counter",
                "-o",
                "jsonpath={.spec.workerImage}",
                check=False,
            ).stdout.strip()
        if not worker_img:
            raise RuntimeError(
                "workerImage not configured (pass worker_image / SUBSTRATE_WORKER_IMAGE) "
                "and not found on ate-demo-counter/counter WorkerPool"
            )

        from benchmark.adapters.placement import (
            apply_node_selector,
            resolve_workload_node,
        )

        expected_node = resolve_workload_node(kubectl_cmd=self._kubectl_cmd())
        self._expected_workload_node = expected_node
        cpu_millicores = parse_cpu_millicores(cpu)
        memory_bytes = parse_memory_bytes(memory)
        # WorkerPool CRD (ate.dev/v1) places scheduling on template directly
        # (nodeSelector, tolerations, …). Do not nest under template.spec —
        # that PodSpec shape is rejected by strict CRD validation.
        limit_cpu_m = max(3000, cpu_millicores + 1000)
        limit_cpu = (
            str(limit_cpu_m // 1000) if limit_cpu_m % 1000 == 0 else f"{limit_cpu_m}m"
        )
        gib = 1024**3
        limit_mem_b = max(6 * gib, memory_bytes + 2 * gib)
        limit_mem = (
            f"{limit_mem_b // gib}Gi"
            if limit_mem_b % gib == 0
            else f"{max(1, limit_mem_b // (1024**2))}Mi"
        )
        template: dict[str, Any] = {
            "resources": {
                "limits": {"cpu": limit_cpu, "memory": limit_mem},
                "requests": {"cpu": cpu, "memory": memory},
            },
        }
        apply_node_selector(template, expected_node)
        self._kubectl_apply(
            {
                "apiVersion": "ate.dev/v1",
                "kind": "WorkerPool",
                "metadata": {
                    "name": self.worker_pool,
                    "namespace": self.atespace,
                    "labels": {"workload": "benchmark-worker"},
                },
                "spec": {
                    "replicas": 1,
                    "sandboxClasses": [{"name": "gvisor"}],
                    "template": template,
                    "workerImage": worker_img,
                },
            }
        )

        deadline = self._clock() + 300
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            ready = self._kubectl(
                "get",
                "workerpool",
                self.worker_pool,
                "-n",
                self.atespace,
                "-o",
                "jsonpath={.status.readyReplicas}",
                check=False,
            ).stdout.strip()
            if ready == "1":
                break
            poll_s = sleep_backoff(
                self._sleeper, poll_s, deadline - self._clock()
            )
        else:
            raise RuntimeError(f"WorkerPool {self.worker_pool} not ready")

        command_json = json.dumps(list(command))
        existing = self._ate(
            "get", "actor-template", self.template_name, "-a", self.atespace, "-o", "json", check=False
        )
        need_create = True
        if existing.returncode == 0 and existing.stdout.strip():
            try:
                cur = json.loads(existing.stdout)
                cur_container = (cur.get("containers") or [{}])[0]
                cur_img = cur_container.get("image", "")
                cur_cmd = cur_container.get("command") or []
                cur_limits = (cur.get("resources") or {}).get("limits") or {}
                cur_cpu = cur_limits.get("cpuMillicores")
                cur_mem = cur_limits.get("memoryBytes")
            except json.JSONDecodeError:
                cur_img = ""
                cur_cmd = []
                cur_cpu = None
                cur_mem = None
            resources_match = (cur_cpu in (None, cpu_millicores)) and (
                cur_mem in (None, memory_bytes)
            )
            if cur_img == image and list(cur_cmd) == list(command) and resources_match:
                need_create = False
            else:
                self._ate("delete", "actor-template", self.template_name, "-a", self.atespace, check=False)

        if need_create:
            tmpl = (
                f"metadata:\n  atespace: {self.atespace}\n  name: {self.template_name}\n"
                "workerSelector:\n  matchLabels:\n    workload: benchmark-worker\n"
                "containers:\n"
                "- name: django\n"
                f'  image: "{image}"\n'
                f"  command: {command_json}\n"
                "  env:\n"
                "  - name: SWEPERF_DISABLE_INTERNAL_SLEEP\n    value: \"1\"\n"
                "  - name: SWEPERF_TOTAL_STEPS\n    value: \"15\"\n"
                "  - name: PORT\n    value: \"80\"\n"
                "  wakeupProbe:\n    httpGet:\n      path: /health\n      port: 80\n"
                "    timeoutSeconds: 60\n"
                f"resources:\n  limits:\n    cpuMillicores: {cpu_millicores}\n    memoryBytes: {memory_bytes}\n"
                "snapshotConfig:\n  preferredFidelity: SNAPSHOT_FIDELITY_MEMORY\n"
            )
            path = Path(tempfile.gettempdir()) / f"{self.template_name}-{uuid.uuid4().hex}.yaml"
            path.write_text(tmpl, encoding="utf-8")
            created = self._ate("create", "actor-template", "-f", str(path), check=False)
            path.unlink(missing_ok=True)
            if created.returncode != 0:
                raise RuntimeError(f"actor-template create failed: {created.stderr.strip()}")

    def prepare(self, config: Mapping[str, Any]) -> Dict[str, Any]:
        """One-time WorkerPool, ActorTemplate, and version setup outside acquire."""
        self._require_tools()
        image = str(config.get("image", self.image))
        cpu, memory = resolve_cpu_memory(
            config, default_cpu=self.cpu, default_memory=self.memory
        )
        worker_img = config.get("worker_image") or self.worker_image
        launch_cfg = {
            **dict(config),
            "image": image,
            "digest_label": config.get("digest_label", self.digest_label),
        }
        command = resolve_container_command(launch_cfg)
        self._ensure_pool_and_template(
            image, command, cpu=cpu, memory=memory, worker_image=worker_img
        )
        versions = self.platform_versions()
        self._prepared = True
        self._prepared_key = (image, tuple(command), cpu, memory, worker_img)
        self._prepared_versions = versions
        return {
            "atespace": self.atespace,
            "worker_pool": self.worker_pool,
            "template_name": self.template_name,
            "expected_node": getattr(self, "_expected_workload_node", ""),
            "platform_versions": versions,
        }

    def _actor_json(self, actor: str) -> Dict[str, Any]:
        got = self._ate("get", "actor", actor, "-a", self.atespace, "-o", "json", check=False)
        if got.returncode != 0 or not got.stdout.strip():
            raise RuntimeError(f"get actor failed: {got.stderr.strip()}")
        return json.loads(got.stdout)

    def _wait_actor_state(self, actor: str, want: str, timeout_s: int = 300) -> str:
        deadline = self._clock() + timeout_s
        last = ""
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            state = self._actor_json(actor).get("status", {}).get("state", "")
            last = state
            if want in state:
                return state
            if "FAIL" in state or "ERROR" in state:
                raise RuntimeError(f"actor failure state: {state}")
            poll_s = sleep_backoff(
                self._sleeper, poll_s, deadline - self._clock()
            )
        raise TimeoutError(f"actor {actor} did not reach {want}; last={last}")

    def _transport_up(self) -> bool:
        return self._proxy is not None and self._proxy.poll() is None

    def _start_proxy(self, *, wait_health: bool = True) -> Dict[str, float]:
        timing = {"proxy_establish_s": 0.0, "health_s": 0.0}
        t0 = self._clock()
        self._stop_proxy()
        self._proxy = subprocess.Popen(
            [
                self.kubectl_ate,
                "proxy",
                "actor",
                self._actor_name,
                "-a",
                self.atespace,
                f"{self.local_port}:80",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            env=self._env(),
        )
        timing["proxy_establish_s"] = self._clock() - t0
        if not wait_health:
            return timing
        t_h = self._clock()
        deadline = self._clock() + 180
        last_err = ""
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            try:
                health_payload = health(f"http://127.0.0.1:{self.local_port}")
                timing["health_s"] = self._clock() - t_h
                timing["health_payload"] = health_payload
                return timing
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)
                poll_s = sleep_backoff(
                    self._sleeper, poll_s, deadline - self._clock()
                )
        raise RuntimeError(f"substrate proxy /health not reachable: {last_err}")

    def _stop_proxy(self) -> None:
        if self._proxy is not None:
            self._proxy.terminate()
            try:
                self._proxy.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self._proxy.kill()
            self._proxy = None

    def pause_transport(self) -> None:
        self._stop_proxy()

    def ensure_transport(self, handle: LogicalHandle) -> Dict[str, Any]:
        actor = str(handle.meta.get("actor") or self._actor_name)
        self._actor_name = actor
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
                self._stop_proxy()
        timing = self._start_proxy(wait_health=True)
        timing.pop("health_payload", None)
        handle.meta["base_url"] = f"http://127.0.0.1:{self.local_port}"
        return {"already_up": False, **timing}

    def suspend_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Explicit mechanism-experiment suspend (not used on native-idle path)."""
        actor = str(handle.meta["actor"])
        self._stop_proxy()
        sus = self._ate("suspend", "actor", actor, "-a", self.atespace, check=False)
        if sus.returncode != 0:
            raise RuntimeError(f"suspend actor failed: {sus.stderr.strip()}")
        state = self._wait_actor_state(actor, "SUSPENDED")
        return {"state": state}

    def resume_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Explicit mechanism-experiment resume."""
        actor = str(handle.meta["actor"])
        t0 = self._clock()
        resumed = self._ate("resume", "actor", actor, "-a", self.atespace, check=False)
        if resumed.returncode != 0:
            raise RuntimeError(f"resume actor failed: {resumed.stderr.strip()}")
        state = self._wait_actor_state(actor, "RUNNING")
        data = self._actor_json(actor)
        handle.meta["assigned_node"] = data.get("status", {}).get("assignedNode", "")
        handle.meta["actor_uid"] = data.get("metadata", {}).get("uid", handle.meta.get("actor_uid"))
        return {"state": state, "duration_s": self._clock() - t0}

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        image = str(config.get("image", self.image))
        actor = str(config.get("actor_name", f"django-{uuid.uuid4().hex[:8]}"))
        self.local_port = int(config.get("local_port", self.local_port))
        self._actor_name = actor
        cpu, memory = resolve_cpu_memory(
            config, default_cpu=self.cpu, default_memory=self.memory
        )
        worker_img = config.get("worker_image") or self.worker_image
        launch_cfg = {
            **dict(config),
            "image": image,
            "digest_label": config.get("digest_label", self.digest_label),
        }
        command = resolve_container_command(launch_cfg)
        prep_key = (image, tuple(command), cpu, memory, worker_img)
        if not self._prepared or self._prepared_key != prep_key:
            self._require_tools()
            self._ensure_pool_and_template(
                image, command, cpu=cpu, memory=memory, worker_image=worker_img
            )
            versions = self.platform_versions()
        else:
            versions = dict(self._prepared_versions or {})
        cpu_millicores = parse_cpu_millicores(cpu)
        memory_bytes = parse_memory_bytes(memory)

        created = self._ate(
            "create",
            "actor",
            actor,
            "-a",
            self.atespace,
            "--template",
            self.template_name,
            "-o",
            "json",
            check=False,
        )
        if created.returncode != 0:
            raise RuntimeError(f"create actor failed: {created.stderr.strip()}")

        resumed = self._ate("resume", "actor", actor, "-a", self.atespace, check=False)
        if resumed.returncode != 0:
            raise RuntimeError(f"resume actor failed: {resumed.stderr.strip()}")
        self._wait_actor_state(actor, "RUNNING")
        timing = self._start_proxy()
        health_payload = timing.pop("health_payload", None)
        base = f"http://127.0.0.1:{self.local_port}"
        data = self._actor_json(actor)
        assign = data.get("status", {}).get("workerAssignment", {}) or {}
        from benchmark.adapters.placement import verify_placement

        assigned = str(data.get("status", {}).get("assignedNode", "") or "")
        expected_node = str(getattr(self, "_expected_workload_node", "") or "")
        if expected_node:
            verify_placement(
                actual_node=assigned,
                expected_node=expected_node,
                platform=self.name,
            )
        handle = LogicalHandle(
            platform=self.name,
            identity=f"{self.atespace}/{actor}",
            meta={
                "atespace": self.atespace,
                "actor": actor,
                "actor_uid": data.get("metadata", {}).get("uid", ""),
                "base_url": base,
                "transport": "kubectl_ate_proxy",
                "digest_label": self.digest_label,
                "platform_versions": versions,
                "assigned_node": assigned,
                "expected_node": expected_node,
                "worker_pod": assign.get("workerPod"),
                "resource_accounting_boundary": "worker_pod_cgroup_not_isolated_actor",
                "native_idle_policy": {
                    # Substrate suspend is client-explicit (SuspendActor); there is no
                    # ActorTemplate idleTimeout / auto-suspend under pin 90c70ed.
                    "suspend_policy": "client_explicit_SuspendActor_only",
                    "auto_suspend_on_idle": False,
                    "wakeupProbe": "httpGet /health port 80 timeoutSeconds 60",
                    "wakeupProbe_semantics": "one_shot_on_ResumeActor_not_continuous_poll",
                    "snapshot_fidelity": "SNAPSHOT_FIDELITY_MEMORY",
                    "client_transport_paused_during_idle": True,
                    "auto_resume_sandbox_during_verify": self.allow_auto_resume_sandbox,
                    "idle_observation": "kubectl_get_actor_and_worker_cgroup_ssh_every_5s",
                },
                "acquire_transport_timing": timing,
            },
        )
        merge_launch_meta(
            handle.meta,
            image=image,
            command=command,
            cpu=cpu,
            memory=memory,
            extra={
                "resource_limits": {
                    "cpu": cpu,
                    "memory": memory,
                    "cpuMillicores": cpu_millicores,
                    "memoryBytes": memory_bytes,
                    "worker_requests": {"cpu": cpu, "memory": memory},
                    "accounting_boundary": "worker_pod_cgroup_not_isolated_actor",
                },
            },
        )
        if health_payload is not None:
            handle.meta["health"] = health_payload
        else:
            try:
                handle.meta["health"] = health(base)
            except Exception as exc:  # noqa: BLE001
                self.release(handle)
                raise RuntimeError(f"substrate /health failed after acquire: {exc}") from exc
        return handle

    def verify_trace_sha256(self, handle: LogicalHandle, expected: str) -> Dict[str, Any]:
        node = str(handle.meta.get("assigned_node") or "")
        uid = str(handle.meta.get("actor_uid") or "")
        if not node or not uid:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": "missing_node_or_actor_uid_for_trace_check",
                "expected": expected,
                "ssh_target": "",
                "runsc_root": "",
                "runsc_bin": "",
            }
        # Same runsc root/binary + InternalIP SSH target as workspace / validator paths.
        script = build_runsc_trace_verify_bash(uid)
        target = self._node_ssh_target(node)
        got = self._ssh_on_node(node, script)
        stderr = (got.stderr or "").strip()
        diag_rc = None
        for line in stderr.splitlines():
            if line.startswith("RUNSC_DIAG rc="):
                try:
                    diag_rc = int(line.split("rc=", 1)[1].split()[0])
                except (IndexError, ValueError):
                    diag_rc = None
                break
        base_meta = {
            "expected": expected,
            "ssh_target": target,
            "runsc_root": actor_runsc_root(uid),
            "runsc_bin": actor_runsc_bin(uid),
            "assigned_node": node,
            "runsc_exec_rc": diag_rc,
            "runsc_stderr": stderr[:500],
        }
        if got.returncode != 0:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": stderr or (got.stdout or "").strip()[:500],
                **base_meta,
            }
        line = (got.stdout or "").strip().splitlines()[0] if (got.stdout or "").strip() else ""
        parts = line.split()
        actual = parts[0] if parts else ""
        path = parts[1] if len(parts) > 1 else ""
        if len(actual) != 64 or any(c not in "0123456789abcdefABCDEF" for c in actual):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": f"malformed_sha256sum_output:{line[:120]}",
                **base_meta,
            }
        if path and path != "/trace.json":
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "error": f"unexpected_sha256sum_path:{path}",
                **base_meta,
            }
        return {
            "ok": actual.lower() == expected.lower(),
            "actual": actual.lower(),
            "failure_class": "" if actual.lower() == expected.lower() else "trace_sha256_mismatch",
            "runsc_exit_128_stdout_accepted": diag_rc == 128,
            **base_meta,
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

    def _node_ssh_target(self, node_name: str) -> str:
        """Resolve Kubernetes node name to InternalIP for SSH (fallback: name)."""
        ip = self._kubectl(
            "get",
            "node",
            node_name,
            "-o",
            "jsonpath={.status.addresses[?(@.type==\"InternalIP\")].address}",
            check=False,
        ).stdout.strip()
        return ip or node_name

    def _ssh_on_node(self, node: str, script: str) -> subprocess.CompletedProcess[str]:
        """SSH to the worker using InternalIP resolution shared by all runsc paths."""
        target = self._node_ssh_target(node)
        return ssh_bash(target, script, ssh_user=self.ssh_user)

    def _runsc_cat(self, actor_uid: str, node: str, rel: str) -> Optional[str]:
        target = self._node_ssh_target(node)
        script = f"""set -euo pipefail
{build_runsc_resolve_bash(actor_uid)}
ERR=$(mktemp)
set +e
# Capture stdout even when runsc exits 128 ("waiting on pid ... sandbox is not running").
CONTENT=$("$RUNSC" --root="$ROOT" exec django /bin/cat /testbed/{rel} 2>"$ERR")
rc=$?
set -e
if [[ -n "$CONTENT" ]]; then
  printf '%s' "$CONTENT"
  rm -f "$ERR"
  exit 0
fi
echo "runsc_exec_failed rc=$rc err=$(cat "$ERR") target={target} root=$ROOT" >&2
rm -f "$ERR"
exit 2
"""
        proc = self._ssh_on_node(node, script)
        if proc.returncode == 0 and proc.stdout != "":
            return proc.stdout
        return None

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        actor = str(handle.meta.get("actor") or "")
        try:
            data = self._actor_json(actor)
        except Exception as exc:  # noqa: BLE001
            return {"exists": False, "actor": actor, "error": str(exc)}
        status = data.get("status") or {}
        assign = status.get("workerAssignment") or {}
        return {
            "exists": True,
            "actor": actor,
            "uid": (data.get("metadata") or {}).get("uid"),
            "state": status.get("state"),
            "assigned_node": status.get("assignedNode"),
            "worker_pod": assign.get("workerPod"),
            "worker_namespace": assign.get("namespace") or self.atespace,
            "native_idle_policy": handle.meta.get("native_idle_policy"),
        }

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        actor = handle.meta["actor"]
        data = self._actor_json(actor)
        state = data.get("status", {}).get("state", "")
        if "RUNNING" not in state:
            if not self.allow_auto_resume_sandbox:
                return {
                    "files": {},
                    "path_status": {rel: "transport_failure" for rel in WORKSPACE_PATHS},
                    "transport_ok": False,
                    "error": f"actor_not_running state={state}; auto-resume disabled for native-idle",
                }
            resumed = self._ate("resume", "actor", actor, "-a", self.atespace, check=False)
            if resumed.returncode != 0:
                return {
                    "files": {},
                    "path_status": {rel: "transport_failure" for rel in WORKSPACE_PATHS},
                    "transport_ok": False,
                    "error": f"resume for workspace failed: {resumed.stderr.strip()}",
                }
            self._wait_actor_state(actor, "RUNNING")
            self._start_proxy()
            data = self._actor_json(actor)

        actor_uid = data.get("metadata", {}).get("uid") or handle.meta.get("actor_uid")
        node = data.get("status", {}).get("assignedNode") or handle.meta.get("assigned_node")
        if not actor_uid or not node:
            return {
                "files": {},
                "path_status": {rel: "transport_failure" for rel in WORKSPACE_PATHS},
                "transport_ok": False,
                "error": f"workspace inspection missing actor_uid/node (uid={actor_uid} node={node})",
            }

        out: Dict[str, str] = {}
        path_status: Dict[str, str] = {}
        transport_ok = True
        errors: list[str] = []
        for rel in WORKSPACE_PATHS:
            content = self._runsc_cat(str(actor_uid), str(node), rel)
            if content is not None:
                out[rel] = content
                path_status[rel] = "present"
            else:
                # runsc miss: could be missing file or infra; treat empty content attempt as missing
                # when actor is RUNNING (file absent) — distinguish via a probe of /testbed.
                path_status[rel] = "missing"
                errors.append(rel)
        if not out and errors:
            # All paths failed: more likely verification infra than every file missing.
            return {
                "files": {},
                "path_status": {rel: "transport_failure" for rel in WORKSPACE_PATHS},
                "transport_ok": False,
                "error": (
                    "workspace inspection returned no files via runsc "
                    f"(actor_uid={actor_uid} node={node} missing={errors})"
                ),
            }
        return {
            "files": out,
            "path_status": path_status,
            "transport_ok": transport_ok,
            "error": "",
        }

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        detail = self.read_workspace_detailed(handle)
        if detail.get("transport_ok") is False:
            raise RuntimeError(
                f"workspace inspection transport_failure: {detail.get('error')}; "
                "classification=verification_infra_error"
            )
        return detail["files"]

    def run_in_sandbox_django_validator(self, handle: LogicalHandle) -> Dict[str, Any]:
        actor = handle.meta["actor"]
        data = self._actor_json(actor)
        actor_uid = data.get("metadata", {}).get("uid") or handle.meta.get("actor_uid")
        node = data.get("status", {}).get("assignedNode") or handle.meta.get("assigned_node")
        if not actor_uid or not node:
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": "missing actor_uid/node for in-sandbox django check",
            }
        # Decode+exec inside the sandbox (host /tmp is not visible to runsc).
        import base64

        b64 = base64.b64encode(IN_SANDBOX_DJANGO_VALIDATOR.encode()).decode()
        script = f"""set -euo pipefail
{build_runsc_resolve_bash(str(actor_uid))}
ERR=$(mktemp)
set +e
CONTENT=$("$RUNSC" --root="$ROOT" exec django /bin/sh -c 'echo {b64} | base64 -d | /usr/bin/python3 -' 2>"$ERR")
rc=$?
set -e
if [[ -n "$CONTENT" ]]; then
  printf '%s\\n' "$CONTENT"
  rm -f "$ERR"
  exit 0
fi
echo "runsc_django_check_failed rc=$rc err=$(cat "$ERR")" >&2
rm -f "$ERR"
exit 2
"""
        proc = self._ssh_on_node(str(node), script)
        if proc.returncode != 0 or not proc.stdout.strip():
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"rc={proc.returncode} stderr={(proc.stderr or '')[:300]}",
                "ssh_target": self._node_ssh_target(str(node)),
                "runsc_root": actor_runsc_root(str(actor_uid)),
            }
        try:
            return json.loads(proc.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return {
                "ok": False,
                "failure_class": "verification_infra_error",
                "detail": f"bad_json={(proc.stdout or '')[:300]}",
            }

    @staticmethod
    def _parse_sandbox_cgroup_probe_text(text: str) -> Dict[str, Any]:
        """Parse LEAF=/USAGE_USEC=/MEMORY_CURRENT= lines from a probe script."""
        if "PERMISSION_DENIED" in text:
            return {
                "available": False,
                "reason": "permission_denied",
                "detail": text.strip()[:400],
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        if "UNAVAILABLE" in text or "LEAF=" not in text:
            return {
                "available": False,
                "reason": "sandbox_cgroup_leaf_not_found",
                "detail": text.strip()[:400],
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        leaf = ""
        usage_usec = None
        mem_bytes = None
        for line in text.splitlines():
            if line.startswith("LEAF="):
                leaf = line.split("=", 1)[1].strip()
            elif line.startswith("USAGE_USEC="):
                raw = line.split("=", 1)[1].strip()
                usage_usec = int(raw) if raw.isdigit() else None
            elif line.startswith("MEMORY_CURRENT="):
                raw = line.split("=", 1)[1].strip()
                mem_bytes = int(raw) if raw.isdigit() else None
        if usage_usec is None and mem_bytes is None:
            return {
                "available": False,
                "reason": "sandbox_cgroup_counters_unparsed",
                "leaf": leaf,
                "detail": text.strip()[:400],
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        return {
            "available": True,
            "accounting_boundary": "actor_sandbox_cgroup_sentry_plus_gofer_not_app_isolated",
            "comparable_to_native_pod_workload_cgroup": False,
            "leaf": leaf,
            "cpu_usage_seconds": (usage_usec / 1_000_000.0) if usage_usec is not None else None,
            "memory_bytes": mem_bytes,
        }

    @staticmethod
    def _actor_sandbox_cgroup_discover_script(actor_uid: str) -> str:
        """POSIX sh script: locate actor UID cgroup leaf and print counters.

        Avoid bashisms — Dec 13 worker images have ``sh`` but not ``bash``.
        """
        return (
            "set -eu; "
            f"UID={actor_uid}; "
            "ROOT=/sys/fs/cgroup; "
            "CAND=$(find \"$ROOT\" -maxdepth 6 -type d -name \"*$UID*\" 2>/dev/null | head -20 || true); "
            "echo CANDIDATES; printf '%s\\n' \"$CAND\"; "
            "LEAF=; "
            "for d in $CAND; do "
            "  base=$(basename \"$d\"); "
            "  case \"$base\" in *_sandbox|_sandbox|*sandbox*) LEAF=$d; break ;; esac; "
            "done; "
            "if [ -z \"${LEAF:-}\" ]; then "
            "  for d in $CAND; do "
            "    if [ -f \"$d/cpu.stat\" ]; then LEAF=$d; break; fi; "
            "  done; "
            "fi; "
            "if [ -z \"${LEAF:-}\" ] || [ ! -f \"$LEAF/cpu.stat\" ]; then "
            "  echo UNAVAILABLE; exit 0; "
            "fi; "
            "if [ ! -r \"$LEAF/cpu.stat\" ]; then echo PERMISSION_DENIED; exit 0; fi; "
            "echo LEAF=$LEAF; "
            "usage=$(awk '/usage_usec/ {print $2; exit}' \"$LEAF/cpu.stat\" || true); "
            "mem=$(cat \"$LEAF/memory.current\" 2>/dev/null || true); "
            "echo USAGE_USEC=$usage; echo MEMORY_CURRENT=$mem"
        )

    def _probe_actor_sandbox_cgroup_on_host(
        self, *, node_ip: str, actor_uid: str
    ) -> Dict[str, Any]:
        """Passive host-side attempt (node SSH). Often unavailable for private ns."""
        if not node_ip or not actor_uid:
            return {
                "available": False,
                "reason": "missing_node_or_actor_uid",
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        script = self._actor_sandbox_cgroup_discover_script(actor_uid)
        try:
            proc = ssh_bash(node_ip, script, ssh_user=self.ssh_user)
        except Exception as exc:  # noqa: BLE001
            return {
                "available": False,
                "reason": "host_ssh_transport_failure",
                "detail": str(exc)[:400],
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        text = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode != 0:
            return {
                "available": False,
                "reason": f"host_ssh_failed_rc={proc.returncode}",
                "detail": text.strip()[:400],
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        parsed = self._parse_sandbox_cgroup_probe_text(text)
        if parsed.get("available"):
            parsed["source"] = "host_ssh_sandbox_cgroup_v2"
        return parsed

    def _probe_actor_sandbox_cgroup(
        self,
        *,
        namespace: str,
        worker_pod: str,
        actor_uid: str,
        node_ip: str = "",
    ) -> Dict[str, Any]:
        """Opt-in sandbox-leaf sample; never replaces worker-pod campaign metrics.

        Prefer passive host SSH when the leaf is visible. Otherwise kubectl-exec
        with POSIX ``sh`` (worker images often lack ``bash`` — Dec 13 failure).
        Missing shells/paths/permissions stay explicitly unavailable.
        """
        if not worker_pod or not actor_uid:
            return {
                "available": False,
                "reason": "missing_worker_or_actor_uid",
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        if node_ip:
            host = self._probe_actor_sandbox_cgroup_on_host(
                node_ip=node_ip, actor_uid=actor_uid
            )
            if host.get("available"):
                return host
            host_reason = str(host.get("reason") or "host_unavailable")
        else:
            host_reason = "host_node_ip_unknown"

        script = self._actor_sandbox_cgroup_discover_script(actor_uid)
        # Prefer /bin/sh then sh — never require bash.
        last_text = ""
        last_rc = None
        for shell in ("/bin/sh", "sh"):
            proc = self._kubectl(
                "exec",
                "-n",
                namespace,
                worker_pod,
                "--",
                shell,
                "-c",
                script,
                check=False,
            )
            text = (proc.stdout or "") + "\n" + (proc.stderr or "")
            last_text, last_rc = text, proc.returncode
            combined = text.lower()
            if proc.returncode != 0 and (
                'exec: "bash"' in combined
                or f'exec: "{shell}"' in combined
                or "executable file not found" in combined
                or "no such file or directory" in combined
            ):
                continue
            if proc.returncode != 0:
                return {
                    "available": False,
                    "reason": f"kubectl_exec_failed_rc={proc.returncode}",
                    "detail": text.strip()[:400],
                    "host_attempt_reason": host_reason,
                    "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
                }
            parsed = self._parse_sandbox_cgroup_probe_text(text)
            if parsed.get("available"):
                parsed["source"] = "worker_pod_exec_sandbox_cgroup_v2_sh"
                parsed["host_attempt_reason"] = host_reason
            else:
                parsed["host_attempt_reason"] = host_reason
            return parsed

        return {
            "available": False,
            "reason": "worker_container_shell_missing",
            "detail": (last_text or "").strip()[:400],
            "kubectl_rc": last_rc,
            "host_attempt_reason": host_reason,
            "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
        }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        actor = handle.meta.get("actor")
        if not actor:
            return {"unavailable_reason": "no_actor"}
        try:
            data = self._actor_json(str(actor))
        except Exception as exc:  # noqa: BLE001
            return {"unavailable_reason": f"actor_get_failed:{exc}"}
        status = data.get("status") or {}
        assign = status.get("workerAssignment") or {}
        worker_pod = assign.get("workerPod") or ""
        # workerPod may be "ns/name" or just name.
        if "/" in str(worker_pod):
            w_ns, w_name = str(worker_pod).split("/", 1)
        else:
            w_ns, w_name = self.atespace, str(worker_pod)

        out: Dict[str, Any] = {
            "actor_state": status.get("state"),
            "worker_pod": worker_pod,
            "assigned_node": status.get("assignedNode"),
            "source": "",
            # Primary campaign/integral boundary remains the worker pod.
            "accounting_boundary": "worker_pod_cgroup_not_isolated_actor",
        }
        # Record kubectl-ate top worker (often "metrics unavailable" without Metrics API).
        top = self._ate("top", "worker", "-a", self.atespace, "-o", "json", check=False)
        out["top_worker_raw"] = (top.stdout if top.returncode == 0 else top.stderr)[:2000]
        if w_name:
            cgroup = sample_native_pod_resources(
                self._kubectl_cmd(), w_ns, w_name, ssh_user=self.ssh_user
            )
            out.update({k: v for k, v in cgroup.items() if k not in out or k in (
                "cpu_usage_seconds", "memory_bytes", "source", "unavailable_reason", "cgroup_path", "uid"
            )})
            if "cpu_usage_seconds" in cgroup:
                out["source"] = "worker_pod_cgroup_v2_ssh"
        if "cpu_usage_seconds" not in out and not out.get("unavailable_reason"):
            out["unavailable_reason"] = "worker_cgroup_unavailable"
        uid = str(
            handle.meta.get("actor_uid")
            or (data.get("metadata") or {}).get("uid")
            or ""
        )
        # Secondary opt-in diagnostic only; never overwrite primary worker-pod counters.
        if not self.probe_actor_sandbox_cgroup:
            out["actor_sandbox_cgroup"] = {
                "available": False,
                "reason": "actor_sandbox_cgroup_probe_disabled",
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        elif w_name and uid:
            node_ip = str(
                handle.meta.get("node_ip")
                or handle.meta.get("assigned_node_ip")
                or ""
            )
            if not node_ip:
                # Prefer InternalIP of assignedNode when present.
                node_name = str(status.get("assignedNode") or handle.meta.get("assigned_node") or "")
                if node_name:
                    nd = self._kubectl("get", "node", node_name, "-o", "json", check=False)
                    if nd.returncode == 0 and nd.stdout:
                        try:
                            ndoc = json.loads(nd.stdout)
                            for addr in ((ndoc.get("status") or {}).get("addresses") or []):
                                if addr.get("type") == "InternalIP":
                                    node_ip = str(addr.get("address") or "")
                                    break
                        except json.JSONDecodeError:
                            node_ip = ""
            out["actor_sandbox_cgroup"] = self._probe_actor_sandbox_cgroup(
                namespace=w_ns,
                worker_pod=w_name,
                actor_uid=uid,
                node_ip=node_ip,
            )
        else:
            out["actor_sandbox_cgroup"] = {
                "available": False,
                "reason": "missing_worker_or_uid_for_sandbox_probe",
                "accounting_boundary": "actor_sandbox_cgroup_inside_worker_ns",
            }
        return out

    def probe_first_command(self, handle: LogicalHandle, nonce: str) -> Dict[str, Any]:
        """Execute a non-mutating nonce command through Substrate's normal path (LC02)."""
        base = str(handle.meta.get("base_url") or f"http://127.0.0.1:{self.local_port}")
        req = Request(
            urljoin(base.rstrip("/") + "/", "probe"),
            data=json.dumps({"nonce": nonce}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return build_probe_result(
                nonce,
                exit_code=int(data.get("exit_code", 0 if data.get("ok") else 1)),
                stdout=str(data.get("stdout") or ""),
                stderr=str(data.get("stderr") or ""),
                transport="http_probe_ate_proxy",
                probe_exec_ms=data.get("probe_exec_ms"),
            )
        except HTTPError as exc:
            code = exc.code
            exc.close()
            if code != 404:
                return build_probe_result(
                    nonce,
                    exit_code=1,
                    stdout="",
                    stderr=f"http_probe_error_{code}",
                    transport="http_probe_ate_proxy",
                )
        except Exception:  # noqa: BLE001
            # Fall back to Actor-bundled runsc exec for v1 images without /probe.
            pass

        uid = str(handle.meta.get("actor_uid") or "")
        node = str(handle.meta.get("assigned_node") or "")
        if not uid or not node:
            return build_probe_result(
                nonce,
                exit_code=1,
                stdout="",
                stderr="missing_actor_uid_or_assigned_node",
                transport="runsc_exec",
            )
        quoted = shlex.quote(nonce)
        script = f"""set -euo pipefail
{build_runsc_resolve_bash(uid)}
set +e
OUT=$("$RUNSC" --root="$ROOT" exec django /bin/sh -c 'cd /tmp 2>/dev/null || true; printf "%s" "$1"' probe {quoted})
rc=$?
set -e
printf '%s' "$OUT"
if [[ $rc -eq 0 ]]; then
  exit 0
fi
if [[ $rc -eq 128 && "$OUT" == {quoted} ]]; then
  exit 0
fi
exit "$rc"
"""
        proc = self._ssh_on_node(node, script)
        return build_probe_result(
            nonce,
            exit_code=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            transport="runsc_exec",
        )

    def release(self, handle: LogicalHandle) -> None:
        self.release_with_reclaim(handle)

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        self._stop_proxy()
        actor = handle.meta.get("actor")
        uid = str(handle.meta.get("actor_uid") or "")
        node = str(handle.meta.get("assigned_node") or "")
        worker_pod = handle.meta.get("worker_pod")
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "actor": actor,
            "uid": uid,
        }
        if not actor:
            return result
        deleted = self._ate("delete", "actor", str(actor), "-a", self.atespace, check=False)
        result["delete_rc"] = deleted.returncode
        result["delete_stderr"] = (deleted.stderr or "")[:300]
        if deleted.returncode != 0 and not kubectl_not_found(deleted):
            result["error"] = "actor_delete_api_failure"
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "delete_api_or_transport_failure"
            return result
        deadline = self._clock() + self.reclaim_timeout_s
        gone = False
        last_get_error = ""
        poll_s = POLL_INITIAL_S
        while self._clock() < deadline:
            got = self._ate("get", "actor", str(actor), "-a", self.atespace, check=False)
            if kubectl_not_found(got):
                gone = True
                logical_ns = mono_ns_from_clock(self._clock)
                result["logical_deleted_t_mono_ns"] = logical_ns
                result["logical_deleted_t_mono"] = logical_ns / 1_000_000_000.0
                break
            if got.returncode != 0:
                last_get_error = (got.stderr or got.stdout or "").strip()[:300]
                result["unavailable_reason"] = "get_api_or_transport_failure"
                result["get_stderr"] = last_get_error
            poll_s = sleep_backoff(
                self._sleeper, poll_s, deadline - self._clock()
            )
        result["logical_deleted"] = gone
        # Physical: actor runsc root gone. Worker-pod cgroup samples are a
        # different accounting boundary and must not be treated as actor reclaim.
        if gone and uid and node:
            script = f"""set -euo pipefail
[[ ! -d /var/lib/ate/actors/{uid} ]]
"""
            phys_probe = self._ssh_on_node(str(node), script)
            if phys_probe.returncode == 0:
                result["physically_reclaimed"] = True
                result["actor_dir_absent"] = True
                reclaim_ns = mono_ns_from_clock(self._clock)
                result["reclaim_confirmed_t_mono_ns"] = reclaim_ns
                result["reclaim_confirmed_t_mono"] = reclaim_ns / 1_000_000_000.0
            else:
                # SSH/transport failure is not proof the directory still exists.
                err = (phys_probe.stderr or phys_probe.stdout or "").strip()[:300]
                if "No such file" in err or phys_probe.returncode == 1:
                    result["physically_reclaimed"] = False
                    result["actor_dir_absent"] = False
                else:
                    result["physically_reclaimed"] = None
                    result["unavailable_reason"] = "ssh_or_probe_failure"
                    result["probe_stderr"] = err
        elif gone:
            result["physically_reclaimed"] = None
            result["unavailable_reason"] = "missing_node_or_uid_for_reclaim_check"
        else:
            result["physically_reclaimed"] = False
            result["error"] = last_get_error or "actor_still_present_after_timeout"
        if worker_pod and "/" in str(worker_pod):
            result["last_worker_pod"] = worker_pod
        return result
