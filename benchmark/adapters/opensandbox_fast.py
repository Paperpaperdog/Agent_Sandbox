"""OpenSandbox Fast Sandbox adapter for Scenario A."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from datetime import timedelta
from typing import Any, Dict, List, Mapping, Optional, Tuple

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.opensandbox_base import OpenSandboxAdapterBase
from benchmark.adapters.workload_launch import (
    kubectl_not_found,
    resolve_cpu_memory,
)
from benchmark.metrics.cgroup_sample import resolve_pod_placement, ssh_bash
from benchmark.verifiers.django_11099 import IN_SANDBOX_DJANGO_VALIDATOR


def _parse_kv_output(text: str) -> Dict[str, str]:
    parsed: Dict[str, str] = {}
    for line in (text or "").splitlines():
        stripped = line.strip()
        if "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if key and key.replace("_", "").isalnum():
            parsed[key] = value.strip()
    return parsed


def _dns_label(value: str) -> str:
    cleaned = "".join(
        ch if ch.isalnum() or ch == "-" else "-"
        for ch in str(value or "").strip().lower()
    )
    cleaned = "-".join(part for part in cleaned.split("-") if part)
    return cleaned[:63].strip("-") or "unknown"


def _extract_cr_state(status: Mapping[str, Any]) -> Optional[str]:
    for key in ("phase", "state", "status"):
        value = status.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    conditions = status.get("conditions")
    if isinstance(conditions, list):
        for cond in conditions:
            if not isinstance(cond, Mapping):
                continue
            ctype = str(cond.get("type") or "")
            cstatus = str(cond.get("status") or "")
            if ctype == "Suspended" and cstatus == "True":
                return "Suspended"
        for cond in conditions:
            if not isinstance(cond, Mapping):
                continue
            ctype = str(cond.get("type") or "")
            cstatus = str(cond.get("status") or "")
            if ctype == "Ready":
                if cstatus == "True":
                    return "Ready"
                reason = str(cond.get("reason") or "").strip()
                return reason or "NotReady"
    return None


def _normalize_cgroup_path(raw: str) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    if value.startswith("/sys/fs/cgroup"):
        return value.rstrip("/")
    if value.startswith("/"):
        return ("/sys/fs/cgroup" + value).rstrip("/")
    return ""


def build_fast_host_discover_script(
    *,
    sandbox_id: str,
    cr_uid: str = "",
    vm_id: str = "",
    hint_pid: str = "",
    hint_cgroup: str = "",
    state_root: str = "/var/lib/fast-sandbox/firecracker",
) -> str:
    """Build a passive host SSH script to locate a Firecracker VM process/cgroup.

    Uses FC_* variable names (never readonly bash UID).
    """
    return f"""set -euo pipefail
FC_SANDBOX_ID={shlex.quote(sandbox_id)}
FC_CR_UID={shlex.quote(cr_uid)}
FC_CR_UID_32={shlex.quote(cr_uid[:32] if len(cr_uid) >= 32 else "")}
FC_VM_ID={shlex.quote(vm_id)}
FC_HINT_PID={shlex.quote(str(hint_pid or ""))}
FC_HINT_CGROUP={shlex.quote(_normalize_cgroup_path(hint_cgroup))}
FC_STATE_ROOT={shlex.quote(state_root)}

matches_tokens() {{
  local haystack="$1"
  [[ -n "$FC_SANDBOX_ID" && "$haystack" == *"$FC_SANDBOX_ID"* ]] && return 0
  [[ -n "$FC_VM_ID" && "$haystack" == *"$FC_VM_ID"* ]] && return 0
  [[ -n "$FC_CR_UID" && "$haystack" == *"$FC_CR_UID"* ]] && return 0
  [[ -n "$FC_CR_UID_32" && "$haystack" == *"$FC_CR_UID_32"* ]] && return 0
  return 1
}}

proc_is_firecracker() {{
  local p="$1"
  local comm="" cmd=""
  comm=$(cat "/proc/$p/comm" 2>/dev/null || true)
  cmd=$(tr '\\0' ' ' < "/proc/$p/cmdline" 2>/dev/null || true)
  [[ "$comm" == "firecracker-run" || "$cmd" == *firecracker-runtime* ]] && return 1
  [[ "$comm" == "firecracker" || "$cmd" == */firecracker" "* || "$cmd" == firecracker" "* ]]
}}

is_dedicated_cgroup() {{
  local cg="$1"
  local target_pid="$2"
  [[ -n "$cg" && -d "$cg" ]] || return 1
  [[ "$cg" == "/sys/fs/cgroup" || "$cg" == "/sys/fs/cgroup/system.slice" || "$cg" == "/sys/fs/cgroup/kubepods.slice" ]] && return 1
  if matches_tokens "$cg"; then
    return 0
  fi
  if [[ "$cg" == *cri-containerd-* || "$cg" == *docker-* ]]; then
    return 1
  fi
  if [[ -f "$cg/cgroup.procs" ]]; then
    local total=0 non_fc=0 cp="" ccomm="" ccmd=""
    while read -r cp; do
      [[ -n "$cp" ]] || continue
      total=$((total + 1))
      ccomm=$(cat "/proc/$cp/comm" 2>/dev/null || true)
      ccmd=$(tr '\\0' ' ' < "/proc/$cp/cmdline" 2>/dev/null || true)
      if [[ "$ccomm" != *firecracker* && "$ccomm" != *jailer* && "$ccmd" != *firecracker* && "$ccmd" != *jailer* ]]; then
        non_fc=$((non_fc + 1))
      fi
    done < "$cg/cgroup.procs"
    if [[ "$total" -ge 1 && "$non_fc" -eq 0 ]]; then
      return 0
    fi
  fi
  return 1
}}

FOUND_PID=""
MATCH_SOURCE=""

if [[ -n "$FC_HINT_PID" && -r "/proc/$FC_HINT_PID/stat" ]]; then
  if proc_is_firecracker "$FC_HINT_PID"; then
    FOUND_PID="$FC_HINT_PID"
    MATCH_SOURCE="hint_pid"
  fi
fi

if [[ -z "$FOUND_PID" ]]; then
  for pdir in /proc/[0-9]*; do
    p="${{pdir#/proc/}}"
    [[ -r "$pdir/cmdline" ]] || continue
    if ! proc_is_firecracker "$p"; then
      continue
    fi
    cmd=$(tr '\\0' ' ' < "$pdir/cmdline" 2>/dev/null || true)
    if matches_tokens "$cmd"; then
      FOUND_PID="$p"
      MATCH_SOURCE="proc_cmdline"
      break
    fi
    cwd=$(readlink "$pdir/cwd" 2>/dev/null || true)
    if matches_tokens "$cwd"; then
      FOUND_PID="$p"
      MATCH_SOURCE="proc_cwd"
      break
    fi
    cgline=$(cat "$pdir/cgroup" 2>/dev/null || true)
    if matches_tokens "$cgline"; then
      FOUND_PID="$p"
      MATCH_SOURCE="proc_cgroup"
      break
    fi
    for fd in "$pdir"/fd/*; do
      target=$(readlink "$fd" 2>/dev/null || true)
      if matches_tokens "$target"; then
        FOUND_PID="$p"
        MATCH_SOURCE="proc_fd"
        break 2
      fi
    done
  done
fi

FOUND_STARTTIME=""
FOUND_CGROUP=""
DEDICATED_CGROUP=0

if [[ -n "$FOUND_PID" && -r "/proc/$FOUND_PID/stat" ]]; then
  stat_line=$(cat "/proc/$FOUND_PID/stat" 2>/dev/null || true)
  if [[ -n "$stat_line" ]]; then
    rest="${{stat_line##*) }}"
    read -r -a stat_arr <<< "$rest"
    if [[ "${{#stat_arr[@]}}" -gt 19 ]]; then
      FOUND_STARTTIME="${{stat_arr[19]}}"
    fi
  fi
  cg_rel=$(awk -F: '$1=="0" {{print $3; exit}}' "/proc/$FOUND_PID/cgroup" 2>/dev/null || true)
  if [[ -n "$cg_rel" && -d "/sys/fs/cgroup$cg_rel" ]]; then
    FOUND_CGROUP="/sys/fs/cgroup$cg_rel"
  fi
fi

if [[ -n "$FC_HINT_CGROUP" && -d "$FC_HINT_CGROUP" && "$FC_HINT_CGROUP" != "/sys/fs/cgroup" ]]; then
  FOUND_CGROUP="$FC_HINT_CGROUP"
  DEDICATED_CGROUP=1
elif [[ -n "$FOUND_CGROUP" ]]; then
  if is_dedicated_cgroup "$FOUND_CGROUP" "$FOUND_PID"; then
    DEDICATED_CGROUP=1
  fi
fi

VM_STATE_DIR=""
for base in "$FC_STATE_ROOT/jails/firecracker" "$FC_STATE_ROOT/sandboxes" "$FC_STATE_ROOT" "/run/fast-sandbox/firecracker"; do
  [[ -d "$base" ]] || continue
  for tok in "$FC_SANDBOX_ID" "$FC_VM_ID" "$FC_CR_UID" "$FC_CR_UID_32"; do
    [[ -n "$tok" ]] || continue
    if [[ -e "$base/$tok" ]]; then
      VM_STATE_DIR="$base/$tok"
      break 2
    fi
  done
done

if [[ -n "$FOUND_PID" || "$DEDICATED_CGROUP" -eq 1 ]]; then
  echo "fc_found=1"
else
  echo "fc_found=0"
fi
echo "fc_pid=$FOUND_PID"
echo "fc_starttime=$FOUND_STARTTIME"
echo "fc_cgroup=$FOUND_CGROUP"
echo "fc_dedicated_cgroup=$DEDICATED_CGROUP"
echo "fc_vm_state_dir=$VM_STATE_DIR"
echo "fc_match_source=$MATCH_SOURCE"
"""


def build_fast_host_sample_script(
    *,
    sandbox_id: str,
    cr_uid: str = "",
    vm_id: str = "",
    pid: str = "",
    starttime: str = "",
    cgroup_path: str = "",
    dedicated_cgroup: bool = False,
    state_root: str = "/var/lib/fast-sandbox/firecracker",
) -> str:
    """Build a passive host SSH script to read Firecracker CPU & memory counters.

    Prefers dedicated per-VM cgroup v2 (`cpu.stat` + `memory.current`). When no
    dedicated cgroup exists (e.g. VM runs inside a shared runtime cgroup), reads
    exact per-process cumulative CPU ticks from `/proc/<pid>/stat` and host RSS
    memory from `/proc/<pid>/status` (plus PSS from `smaps_rollup` if readable).
    """
    return f"""set -euo pipefail
FC_SANDBOX_ID={shlex.quote(sandbox_id)}
FC_CR_UID={shlex.quote(cr_uid)}
FC_CR_UID_32={shlex.quote(cr_uid[:32] if len(cr_uid) >= 32 else "")}
FC_VM_ID={shlex.quote(vm_id)}
FC_PID={shlex.quote(str(pid or ""))}
FC_STARTTIME={shlex.quote(str(starttime or ""))}
FC_CGROUP={shlex.quote(_normalize_cgroup_path(cgroup_path))}
FC_DEDICATED_CGROUP={1 if dedicated_cgroup else 0}
FC_STATE_ROOT={shlex.quote(state_root)}

matches_tokens() {{
  local haystack="$1"
  [[ -n "$FC_SANDBOX_ID" && "$haystack" == *"$FC_SANDBOX_ID"* ]] && return 0
  [[ -n "$FC_VM_ID" && "$haystack" == *"$FC_VM_ID"* ]] && return 0
  [[ -n "$FC_CR_UID" && "$haystack" == *"$FC_CR_UID"* ]] && return 0
  [[ -n "$FC_CR_UID_32" && "$haystack" == *"$FC_CR_UID_32"* ]] && return 0
  return 1
}}

proc_is_firecracker() {{
  local p="$1"
  local comm="" cmd=""
  comm=$(cat "/proc/$p/comm" 2>/dev/null || true)
  cmd=$(tr '\\0' ' ' < "/proc/$p/cmdline" 2>/dev/null || true)
  [[ "$comm" == "firecracker-run" || "$cmd" == *firecracker-runtime* ]] && return 1
  [[ "$comm" == "firecracker" || "$cmd" == */firecracker" "* || "$cmd" == firecracker" "* ]]
}}

read_proc_stat_fields() {{
  local p="$1"
  local stat_line rest
  stat_line=$(cat "/proc/$p/stat" 2>/dev/null || true)
  [[ -n "$stat_line" ]] || return 1
  rest="${{stat_line##*) }}"
  read -r -a STAT_ARR <<< "$rest"
  [[ "${{#STAT_ARR[@]}}" -gt 19 ]] || return 1
  return 0
}}

if [[ "$FC_DEDICATED_CGROUP" -eq 1 && -n "$FC_CGROUP" && -d "$FC_CGROUP" ]]; then
  echo "sample_mode=cgroup_v2"
  echo "cgroup_path=$FC_CGROUP"
  if [[ -f "$FC_CGROUP/cpu.stat" ]]; then
    usage=$(awk '/^usage_usec /{{print $2; exit}}' "$FC_CGROUP/cpu.stat" 2>/dev/null || true)
    [[ -n "$usage" ]] && echo "usage_usec=$usage"
  fi
  if [[ -f "$FC_CGROUP/memory.current" ]]; then
    mem=$(cat "$FC_CGROUP/memory.current" 2>/dev/null || true)
    [[ -n "$mem" ]] && echo "memory_current=$mem"
  fi
  exit 0
fi

ACTIVE_PID=""
ACTIVE_STARTTIME=""

if [[ -n "$FC_PID" && -r "/proc/$FC_PID/stat" ]]; then
  if read_proc_stat_fields "$FC_PID"; then
    cur_start="${{STAT_ARR[19]}}"
    if [[ -n "$FC_STARTTIME" && "$cur_start" == "$FC_STARTTIME" ]]; then
      ACTIVE_PID="$FC_PID"
      ACTIVE_STARTTIME="$cur_start"
    elif [[ -z "$FC_STARTTIME" ]] && proc_is_firecracker "$FC_PID"; then
      ACTIVE_PID="$FC_PID"
      ACTIVE_STARTTIME="$cur_start"
    fi
  fi
fi

if [[ -z "$ACTIVE_PID" ]]; then
  for pdir in /proc/[0-9]*; do
    p="${{pdir#/proc/}}"
    [[ -r "$pdir/cmdline" ]] || continue
    if ! proc_is_firecracker "$p"; then
      continue
    fi
    cmd=$(tr '\\0' ' ' < "$pdir/cmdline" 2>/dev/null || true)
    cwd=$(readlink "$pdir/cwd" 2>/dev/null || true)
    cgline=$(cat "$pdir/cgroup" 2>/dev/null || true)
    matched=0
    if matches_tokens "$cmd" || matches_tokens "$cwd" || matches_tokens "$cgline"; then
      matched=1
    else
      for fd in "$pdir"/fd/*; do
        target=$(readlink "$fd" 2>/dev/null || true)
        if matches_tokens "$target"; then
          matched=1
          break
        fi
      done
    fi
    if [[ "$matched" -eq 1 ]] && read_proc_stat_fields "$p"; then
      ACTIVE_PID="$p"
      ACTIVE_STARTTIME="${{STAT_ARR[19]}}"
      break
    fi
  done
fi

if [[ -z "$ACTIVE_PID" ]]; then
  echo "sample_mode=none"
  echo "fc_process_running=0"
  echo "unavailable_reason=firecracker_process_not_running"
  exit 0
fi

read_proc_stat_fields "$ACTIVE_PID"
clk_tck=$(getconf CLK_TCK 2>/dev/null || echo 100)
utime="${{STAT_ARR[11]}}"
stime="${{STAT_ARR[12]}}"
rss_kb=$(awk '/^VmRSS:/{{print $2; exit}}' "/proc/$ACTIVE_PID/status" 2>/dev/null || true)
pss_kb=$(awk '/^Pss:/{{print $2; exit}}' "/proc/$ACTIVE_PID/smaps_rollup" 2>/dev/null || true)
echo "sample_mode=proc_stat"
echo "fc_process_running=1"
echo "fc_pid=$ACTIVE_PID"
echo "fc_starttime=$ACTIVE_STARTTIME"
echo "utime_ticks=$utime"
echo "stime_ticks=$stime"
echo "clk_tck=$clk_tck"
[[ -n "$rss_kb" ]] && echo "vm_rss_kb=$rss_kb"
[[ -n "$pss_kb" ]] && echo "smaps_pss_kb=$pss_kb"
"""


def build_fast_host_reclaim_script(
    *,
    sandbox_id: str,
    cr_uid: str = "",
    vm_id: str = "",
    pid: str = "",
    starttime: str = "",
    cgroup_path: str = "",
    dedicated_cgroup: bool = False,
    vm_state_dir: str = "",
) -> str:
    """Build a passive host SSH script to verify Firecracker process & cgroup absence."""
    return f"""set -euo pipefail
FC_SANDBOX_ID={shlex.quote(sandbox_id)}
FC_CR_UID={shlex.quote(cr_uid)}
FC_CR_UID_32={shlex.quote(cr_uid[:32] if len(cr_uid) >= 32 else "")}
FC_VM_ID={shlex.quote(vm_id)}
FC_PID={shlex.quote(str(pid or ""))}
FC_STARTTIME={shlex.quote(str(starttime or ""))}
FC_CGROUP={shlex.quote(_normalize_cgroup_path(cgroup_path))}
FC_DEDICATED_CGROUP={1 if dedicated_cgroup else 0}
FC_VM_STATE_DIR={shlex.quote(str(vm_state_dir or ""))}

matches_tokens() {{
  local haystack="$1"
  [[ -n "$FC_SANDBOX_ID" && "$haystack" == *"$FC_SANDBOX_ID"* ]] && return 0
  [[ -n "$FC_VM_ID" && "$haystack" == *"$FC_VM_ID"* ]] && return 0
  [[ -n "$FC_CR_UID" && "$haystack" == *"$FC_CR_UID"* ]] && return 0
  [[ -n "$FC_CR_UID_32" && "$haystack" == *"$FC_CR_UID_32"* ]] && return 0
  return 1
}}

proc_is_firecracker() {{
  local p="$1"
  local comm="" cmd=""
  comm=$(cat "/proc/$p/comm" 2>/dev/null || true)
  cmd=$(tr '\\0' ' ' < "/proc/$p/cmdline" 2>/dev/null || true)
  [[ "$comm" == "firecracker-run" || "$cmd" == *firecracker-runtime* ]] && return 1
  [[ "$comm" == "firecracker" || "$cmd" == */firecracker" "* || "$cmd" == firecracker" "* ]]
}}

PROC_PRESENT=0
MATCHED_PID=""

if [[ -n "$FC_PID" && -r "/proc/$FC_PID/stat" ]]; then
  stat_line=$(cat "/proc/$FC_PID/stat" 2>/dev/null || true)
  if [[ -n "$stat_line" ]]; then
    rest="${{stat_line##*) }}"
    read -r -a stat_arr <<< "$rest"
    cur_start=""
    if [[ "${{#stat_arr[@]}}" -gt 19 ]]; then
      cur_start="${{stat_arr[19]}}"
    fi
    if [[ -n "$FC_STARTTIME" && "$cur_start" == "$FC_STARTTIME" ]]; then
      PROC_PRESENT=1
      MATCHED_PID="$FC_PID"
    elif [[ -z "$FC_STARTTIME" ]] && proc_is_firecracker "$FC_PID"; then
      PROC_PRESENT=1
      MATCHED_PID="$FC_PID"
    fi
  fi
fi

if [[ "$PROC_PRESENT" -eq 0 ]]; then
  for pdir in /proc/[0-9]*; do
    p="${{pdir#/proc/}}"
    [[ -r "$pdir/cmdline" ]] || continue
    if ! proc_is_firecracker "$p"; then
      continue
    fi
    cmd=$(tr '\\0' ' ' < "$pdir/cmdline" 2>/dev/null || true)
    cwd=$(readlink "$pdir/cwd" 2>/dev/null || true)
    cgline=$(cat "$pdir/cgroup" 2>/dev/null || true)
    if matches_tokens "$cmd" || matches_tokens "$cwd" || matches_tokens "$cgline"; then
      PROC_PRESENT=1
      MATCHED_PID="$p"
      break
    fi
    for fd in "$pdir"/fd/*; do
      target=$(readlink "$fd" 2>/dev/null || true)
      if matches_tokens "$target"; then
        PROC_PRESENT=1
        MATCHED_PID="$p"
        break 2
      fi
    done
  done
fi

CGROUP_PRESENT=na
if [[ "$FC_DEDICATED_CGROUP" -eq 1 && -n "$FC_CGROUP" ]]; then
  if [[ -d "$FC_CGROUP" ]]; then
    CGROUP_PRESENT=1
  else
    CGROUP_PRESENT=0
  fi
fi

STATE_DIR_PRESENT=na
if [[ -n "$FC_VM_STATE_DIR" ]]; then
  if [[ -e "$FC_VM_STATE_DIR" ]]; then
    STATE_DIR_PRESENT=1
  else
    STATE_DIR_PRESENT=0
  fi
fi

echo "probe_ok=1"
echo "process_present=$PROC_PRESENT"
echo "matched_pid=$MATCHED_PID"
echo "cgroup_present=$CGROUP_PRESENT"
echo "vm_state_dir_present=$STATE_DIR_PRESENT"
"""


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
        ssh_user: str = "root",
        firecracker_state_root: str = "/var/lib/fast-sandbox/firecracker",
        idle_policy: Optional[Mapping[str, Any]] = None,
        sdk: Any = None,
        clock: Any = time.monotonic,
        sleeper: Any = time.sleep,
    ) -> None:
        env_domain = os.environ.get("OPEN_SANDBOX_DOMAIN")
        effective_domain = (
            env_domain
            if env_domain and (not domain or domain == "localhost:8080")
            else domain
        )
        env_proxy = os.environ.get("OPEN_SANDBOX_USE_SERVER_PROXY", "").strip().lower()
        effective_use_server_proxy = (
            env_proxy in {"1", "true", "yes"}
            if env_proxy in {"1", "true", "yes", "0", "false", "no"}
            else use_server_proxy
        )
        super().__init__(
            domain=effective_domain,
            api_key=api_key,
            protocol=protocol,
            request_timeout_s=request_timeout_s,
            ready_timeout_s=ready_timeout_s,
            poll_interval_s=poll_interval_s,
            reclaim_timeout_s=reclaim_timeout_s,
            use_server_proxy=effective_use_server_proxy,
            system_namespace=system_namespace,
            kubeconfig=kubeconfig,
            context=context,
            sdk=sdk,
            clock=clock,
            sleeper=sleeper,
        )
        self.template_id = template_id or os.environ.get(
            "OPENSANDBOX_FAST_TEMPLATE_ID"
        )
        self.namespace = namespace
        self.ssh_user = ssh_user
        self.firecracker_state_root = firecracker_state_root
        self.idle_policy = dict(idle_policy or {})

    def _ssh_bash(
        self, node: str, script: str
    ) -> subprocess.CompletedProcess[str]:
        return ssh_bash(node, script, ssh_user=self.ssh_user)

    def _resolve_node_ip(self, node_name: str) -> str:
        if not node_name:
            return ""
        try:
            got = self._kubectl("get", "node", node_name, "-o", "json", check=False)
        except (OSError, FileNotFoundError):
            return ""
        if got.returncode != 0 or not (got.stdout or "").strip():
            return ""
        try:
            data = json.loads(got.stdout)
        except json.JSONDecodeError:
            return ""
        for addr in ((data.get("status") or {}).get("addresses") or []):
            if isinstance(addr, Mapping) and addr.get("type") == "InternalIP":
                return str(addr.get("address") or "")
        return ""

    def _list_firecracker_nodes(self) -> List[Tuple[str, str]]:
        try:
            got = self._kubectl(
                "get",
                "nodes",
                "-l",
                "fast-sandbox.io/firecracker-node=true",
                "-o",
                "json",
                check=False,
            )
        except (OSError, FileNotFoundError):
            return []
        if got.returncode != 0 or not (got.stdout or "").strip():
            return []
        try:
            data = json.loads(got.stdout)
        except json.JSONDecodeError:
            return []
        nodes: List[Tuple[str, str]] = []
        for item in data.get("items") or []:
            if not isinstance(item, Mapping):
                continue
            name = str((item.get("metadata") or {}).get("name") or "")
            ip = ""
            for addr in ((item.get("status") or {}).get("addresses") or []):
                if isinstance(addr, Mapping) and addr.get("type") == "InternalIP":
                    ip = str(addr.get("address") or "")
                    break
            if name or ip:
                nodes.append((name, ip))
        return nodes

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
        phase = (
            status.get("phase")
            if isinstance(status, Mapping)
            else getattr(status, "phase", "")
        )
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
                "platform": _dns_label(self.name),
                "digest-label": _dns_label(str(config.get("digest_label") or "")),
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
                "resource_accounting_boundary": (
                    "opensandbox_fast_host_firecracker_preferred"
                ),
                "resource_limits": {"cpu": cpu, "memory": memory, "disk": disk},
            },
        )
        self._capture_deployed_versions(
            handle,
            deployments=("opensandbox-server", "fast-sandbox-controller"),
            daemonsets=("firecracker-runtime",),
        )
        self._capture_fast_host_reclaim_identities(handle)
        return handle

    def _discover_host_firecracker_identity(
        self,
        node: str,
        *,
        sandbox_id: str,
        cr_uid: str = "",
        vm_id: str = "",
        hint_pid: str = "",
        hint_cgroup: str = "",
    ) -> Dict[str, Any]:
        if not node:
            return {
                "host_observed": False,
                "host_discovery_error": "missing_host_node",
            }
        script = build_fast_host_discover_script(
            sandbox_id=sandbox_id,
            cr_uid=cr_uid,
            vm_id=vm_id,
            hint_pid=hint_pid,
            hint_cgroup=hint_cgroup,
            state_root=self.firecracker_state_root,
        )
        try:
            proc = self._ssh_bash(node, script)
        except (OSError, FileNotFoundError) as exc:
            return {
                "host_observed": False,
                "host_discovery_error": f"ssh_unavailable:{exc}"[:300],
            }
        text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        if proc.returncode != 0:
            return {
                "host_observed": False,
                "host_discovery_error": f"ssh_rc={proc.returncode}:{text.strip()[:250]}",
                "ssh_rc": proc.returncode,
            }
        kv = _parse_kv_output(proc.stdout or "")
        found = kv.get("fc_found") == "1"
        pid = kv.get("fc_pid") or ""
        starttime = kv.get("fc_starttime") or ""
        cgroup = _normalize_cgroup_path(kv.get("fc_cgroup") or "")
        dedicated = kv.get("fc_dedicated_cgroup") == "1"
        vm_state_dir = kv.get("fc_vm_state_dir") or ""
        match_source = kv.get("fc_match_source") or ""
        out: Dict[str, Any] = {
            "host_observed": bool(found and (pid or (dedicated and cgroup))),
            "firecracker_pid": pid or None,
            "firecracker_starttime": starttime or None,
            "cgroup_path": cgroup or None,
            "dedicated_cgroup": dedicated if (cgroup or found) else None,
            "vm_state_dir": vm_state_dir or None,
            "match_source": match_source or None,
        }
        if not out["host_observed"]:
            out["host_discovery_error"] = "firecracker_process_or_cgroup_not_found_on_host"
        return out

    def _capture_fast_host_reclaim_identities(
        self, handle: LogicalHandle
    ) -> Dict[str, Any]:
        """Record CR and host Firecracker identities before destroy.

        Never fabricates PIDs or cgroup paths: if host confirmation fails,
        `host_observed_before_delete` stays False so physical reclaim stays None
        (acceptance BLOCKED) instead of risking a false-positive absence check.
        """
        sandbox_id = str(handle.meta.get("sandbox_id") or "")
        namespace = str(handle.meta.get("namespace", self.namespace))
        probe: Dict[str, Any] = {
            "sandbox_id": sandbox_id,
            "namespace": namespace,
            "physical_boundary": "fast_firecracker_guest_process_or_cgroup",
            "probe_status": "identities_incomplete",
            "host_observed_before_delete": False,
        }
        try:
            got = self._kubectl(
                "get",
                "sandboxes.sandbox.fast.io",
                sandbox_id,
                "-n",
                namespace,
                "-o",
                "json",
                check=False,
            )
        except (OSError, FileNotFoundError) as exc:
            probe["cr_get_error"] = f"kubectl_unavailable:{exc}"[:400]
            handle.meta["fast_host_reclaim_identities"] = probe
            return probe
        if got.returncode != 0:
            probe["cr_get_error"] = (got.stderr or got.stdout or "")[:400]
            handle.meta["fast_host_reclaim_identities"] = probe
            return probe
        try:
            data = json.loads(got.stdout)
        except json.JSONDecodeError as exc:
            probe["cr_parse_error"] = str(exc)[:200]
            handle.meta["fast_host_reclaim_identities"] = probe
            return probe

        meta = data.get("metadata") or {}
        spec = data.get("spec") or {}
        status = data.get("status") or {}
        alloc = status.get("allocation") if isinstance(status.get("allocation"), Mapping) else {}
        placement = status.get("placement") if isinstance(status.get("placement"), Mapping) else {}
        ann = meta.get("annotations") if isinstance(meta.get("annotations"), Mapping) else {}
        assignment: Dict[str, Any] = {}
        raw_assignment = ann.get("sandbox.fast.io/assignment")
        if isinstance(raw_assignment, str) and raw_assignment.strip():
            try:
                parsed_assignment = json.loads(raw_assignment)
                if isinstance(parsed_assignment, Mapping):
                    assignment = dict(parsed_assignment)
            except json.JSONDecodeError:
                assignment = {}

        cr_uid = str(meta.get("uid") or "")
        node_name = str(
            status.get("nodeName")
            or status.get("node")
            or alloc.get("nodeName")
            or placement.get("nodeName")
            or assignment.get("nodeName")
            or spec.get("nodeName")
            or ""
        )
        node_ip = str(status.get("hostIP") or alloc.get("hostIP") or "")
        fastlet_pod = str(
            status.get("podName")
            or status.get("fastletPod")
            or status.get("fastletPodName")
            or placement.get("fastletName")
            or assignment.get("fastletName")
            or alloc.get("podName")
            or ""
        )
        if assignment.get("runtimeInstanceID"):
            probe["runtime_instance_id"] = str(assignment["runtimeInstanceID"])
        if not node_name and not node_ip and fastlet_pod:
            place = resolve_pod_placement(
                self._kubectl_base(), namespace, fastlet_pod
            )
            node_name = str(place.get("node_name") or "")
            node_ip = str(place.get("node_ip") or "")
        if node_name and not node_ip:
            node_ip = self._resolve_node_ip(node_name)

        probe["cr_uid"] = cr_uid
        probe["node_name"] = node_name
        probe["node_ip"] = node_ip
        if fastlet_pod:
            probe["fastlet_pod"] = fastlet_pod

        hint_pid = ""
        hint_cgroup = ""
        vm_id = ""
        for key in ("firecrackerPid", "vmId", "cgroupPath", "jailerPid"):
            if key in status and status.get(key) is not None:
                probe[key] = status.get(key)
        if status.get("firecrackerPid") is not None:
            hint_pid = str(status.get("firecrackerPid"))
        if status.get("cgroupPath"):
            hint_cgroup = str(status.get("cgroupPath"))
        if status.get("vmId"):
            vm_id = str(status.get("vmId"))

        for key, value in ann.items():
            lowered = str(key).lower()
            if any(tok in lowered for tok in ("pid", "cgroup", "firecracker", "vm")):
                probe[f"annotation:{key}"] = value
                if not hint_pid and "pid" in lowered and str(value).isdigit():
                    hint_pid = str(value)
                if not hint_cgroup and "cgroup" in lowered:
                    hint_cgroup = str(value)
                if not vm_id and ("vmid" in lowered or "vm-id" in lowered or "vm_id" in lowered):
                    vm_id = str(value)
        if vm_id:
            probe["vm_id"] = vm_id

        # Discover concrete host Firecracker PID/cgroup on the target node.
        candidate_nodes: List[Tuple[str, str]] = []
        if node_ip or node_name:
            candidate_nodes.append((node_name, node_ip))
        else:
            candidate_nodes = self._list_firecracker_nodes()

        host_info: Dict[str, Any] = {}
        for cand_name, cand_ip in candidate_nodes:
            target = cand_ip or cand_name
            if not target:
                continue
            attempt = self._discover_host_firecracker_identity(
                target,
                sandbox_id=sandbox_id,
                cr_uid=cr_uid,
                vm_id=vm_id,
                hint_pid=hint_pid,
                hint_cgroup=hint_cgroup,
            )
            host_info = attempt
            if attempt.get("host_observed"):
                if not probe.get("node_name") and cand_name:
                    probe["node_name"] = cand_name
                if not probe.get("node_ip") and cand_ip:
                    probe["node_ip"] = cand_ip
                break

        if host_info:
            for field in (
                "firecracker_pid",
                "firecracker_starttime",
                "cgroup_path",
                "dedicated_cgroup",
                "vm_state_dir",
                "match_source",
                "host_discovery_error",
            ):
                if host_info.get(field) is not None:
                    probe[field] = host_info.get(field)

        if host_info.get("host_observed"):
            probe["host_observed_before_delete"] = True
            probe["probe_status"] = "host_identity_captured"
        elif cr_uid:
            probe["host_observed_before_delete"] = False
            probe["probe_status"] = "cr_uid_captured_host_identity_missing"

        handle.meta["fast_host_reclaim_identities"] = probe
        return probe

    def _probe_host_presence_once(
        self, identities: Mapping[str, Any]
    ) -> Dict[str, Any]:
        node = str(identities.get("node_ip") or identities.get("node_name") or "")
        if not node:
            return {
                "probe_ok": False,
                "process_present": None,
                "cgroup_present": None,
                "unavailable_reason": "fast_host_node_missing",
            }
        script = build_fast_host_reclaim_script(
            sandbox_id=str(identities.get("sandbox_id") or ""),
            cr_uid=str(identities.get("cr_uid") or ""),
            vm_id=str(identities.get("vm_id") or ""),
            pid=str(identities.get("firecracker_pid") or ""),
            starttime=str(identities.get("firecracker_starttime") or ""),
            cgroup_path=str(identities.get("cgroup_path") or ""),
            dedicated_cgroup=bool(identities.get("dedicated_cgroup")),
            vm_state_dir=str(identities.get("vm_state_dir") or ""),
        )
        try:
            proc = self._ssh_bash(node, script)
        except (OSError, FileNotFoundError) as exc:
            return {
                "probe_ok": False,
                "process_present": None,
                "cgroup_present": None,
                "unavailable_reason": "ssh_or_host_probe_failure",
                "probe_stderr": f"ssh_unavailable:{exc}"[:300],
            }
        text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        if proc.returncode != 0:
            return {
                "probe_ok": False,
                "process_present": None,
                "cgroup_present": None,
                "unavailable_reason": "ssh_or_host_probe_failure",
                "ssh_rc": proc.returncode,
                "probe_stderr": text.strip()[:300],
            }
        kv = _parse_kv_output(proc.stdout or "")
        if kv.get("probe_ok") != "1":
            return {
                "probe_ok": False,
                "process_present": None,
                "cgroup_present": None,
                "unavailable_reason": "ssh_or_host_probe_failure",
                "probe_stderr": text.strip()[:300],
            }
        proc_raw = kv.get("process_present")
        cg_raw = kv.get("cgroup_present")
        dir_raw = kv.get("vm_state_dir_present")
        process_present: Optional[bool] = (
            True if proc_raw == "1" else False if proc_raw == "0" else None
        )
        cgroup_present: Optional[bool] = (
            True if cg_raw == "1" else False if cg_raw == "0" else None
        )
        vm_state_dir_present: Optional[bool] = (
            True if dir_raw == "1" else False if dir_raw == "0" else None
        )
        return {
            "probe_ok": True,
            "process_present": process_present,
            "matched_pid": kv.get("matched_pid") or None,
            "cgroup_present": cgroup_present,
            "dedicated_cgroup": bool(identities.get("dedicated_cgroup")),
            "vm_state_dir_present": vm_state_dir_present,
        }

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Passive Fast Sandbox lifecycle via Kubernetes CR + host VM probe.

        Never reconnects the SDK transport during passive idle.
        """
        if self._transport_paused and self._sandbox is None:
            return self._observe_lifecycle_via_k8s_and_host(handle, passive=True)
        k8s = self._observe_lifecycle_via_k8s_and_host(handle, passive=False)
        if k8s.get("exists") is not None or k8s.get("unavailable_reason"):
            return k8s
        return super().observe_lifecycle(handle)

    def _observe_lifecycle_via_k8s_and_host(
        self, handle: LogicalHandle, *, passive: bool
    ) -> Dict[str, Any]:
        sandbox_id = str(handle.meta.get("sandbox_id") or "")
        namespace = str(handle.meta.get("namespace", self.namespace))
        base: Dict[str, Any] = {
            "sandbox_id": sandbox_id,
            "namespace": namespace,
            "passive": passive,
            "source": "kubernetes_fast_sandbox_cr_and_host",
            "origin": handle.meta.get("origin"),
            "native_idle_policy": handle.meta.get("native_idle_policy"),
        }
        if not sandbox_id:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "fast_sandbox_id_missing",
            }
        try:
            cr = self._kubectl(
                "get",
                "sandboxes.sandbox.fast.io",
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
            identities = dict(handle.meta.get("fast_host_reclaim_identities") or {})
            out: Dict[str, Any] = {
                **base,
                "exists": False,
                "state": "NotFound",
                "cr_present": False,
            }
            if identities.get("node_ip") or identities.get("node_name"):
                host = self._probe_host_presence_once(identities)
                out["host_process_present"] = host.get("process_present")
                out["host_cgroup_present"] = host.get("cgroup_present")
                out["host_vm_alive"] = host.get("process_present")
                if not host.get("probe_ok"):
                    out["host_probe_unavailable_reason"] = host.get(
                        "unavailable_reason"
                    )
            return out
        if cr.returncode != 0:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "fast_sandbox_cr_get_failed",
                "detail": (cr.stderr or cr.stdout or "")[:400],
            }
        try:
            data = json.loads(cr.stdout)
        except json.JSONDecodeError:
            return {
                **base,
                "exists": None,
                "state": None,
                "unavailable_reason": "fast_sandbox_cr_json_parse_failure",
            }
        meta = data.get("metadata") or {}
        spec = data.get("spec") or {}
        status = data.get("status") or {}
        cr_uid = str(meta.get("uid") or "")
        state = _extract_cr_state(status) if isinstance(status, Mapping) else None

        identities = dict(handle.meta.get("fast_host_reclaim_identities") or {})
        if not identities.get("host_observed_before_delete"):
            identities = self._capture_fast_host_reclaim_identities(handle)

        node_name = str(
            identities.get("node_name")
            or status.get("nodeName")
            or spec.get("nodeName")
            or ""
        )
        node_ip = str(identities.get("node_ip") or status.get("hostIP") or "")

        host_vm_alive: Optional[bool] = None
        host_process_present: Optional[bool] = None
        host_cgroup_present: Optional[bool] = None
        host_probe_reason: Optional[str] = None
        if node_ip or node_name:
            host = self._probe_host_presence_once(
                {
                    **identities,
                    "sandbox_id": sandbox_id,
                    "cr_uid": cr_uid or identities.get("cr_uid") or "",
                    "node_name": node_name,
                    "node_ip": node_ip,
                }
            )
            host_process_present = host.get("process_present")
            host_cgroup_present = host.get("cgroup_present")
            if host.get("probe_ok"):
                host_vm_alive = bool(host_process_present)
                if host.get("matched_pid") and not identities.get("firecracker_pid"):
                    identities["firecracker_pid"] = host.get("matched_pid")
                    handle.meta["fast_host_reclaim_identities"] = identities
            else:
                host_probe_reason = str(host.get("unavailable_reason") or "")
        else:
            host_probe_reason = "fast_host_node_missing"

        result: Dict[str, Any] = {
            **base,
            "exists": True,
            "state": state,
            "cr_present": True,
            "cr_uid": cr_uid,
            "node_name": node_name or None,
            "node_ip": node_ip or None,
            "firecracker_pid": identities.get("firecracker_pid"),
            "cgroup_path": identities.get("cgroup_path"),
            "dedicated_cgroup": identities.get("dedicated_cgroup"),
            "host_process_present": host_process_present,
            "host_cgroup_present": host_cgroup_present,
            "host_vm_alive": host_vm_alive,
            "unavailable_reason": None,
        }
        if isinstance(status.get("conditions"), list):
            result["conditions"] = [
                {
                    "type": c.get("type"),
                    "status": c.get("status"),
                    "reason": c.get("reason"),
                }
                for c in status["conditions"]
                if isinstance(c, Mapping)
            ]
        if host_probe_reason:
            result["host_probe_unavailable_reason"] = host_probe_reason
        return result

    def _sample_host_firecracker_resources(
        self, handle: LogicalHandle
    ) -> Dict[str, Any]:
        sandbox_id = str(handle.meta.get("sandbox_id") or "")
        identities = dict(handle.meta.get("fast_host_reclaim_identities") or {})
        if not identities.get("host_observed_before_delete"):
            identities = self._capture_fast_host_reclaim_identities(handle)

        node_name = str(identities.get("node_name") or "")
        node_ip = str(identities.get("node_ip") or "")
        node = node_ip or node_name
        if not node:
            return {
                "unavailable_reason": "fast_host_node_missing",
                "accounting_boundary": "opensandbox_fast_host_firecracker",
                "cpu_usage_seconds_estimate": False,
            }

        script = build_fast_host_sample_script(
            sandbox_id=sandbox_id,
            cr_uid=str(identities.get("cr_uid") or ""),
            vm_id=str(identities.get("vm_id") or ""),
            pid=str(identities.get("firecracker_pid") or ""),
            starttime=str(identities.get("firecracker_starttime") or ""),
            cgroup_path=str(identities.get("cgroup_path") or ""),
            dedicated_cgroup=bool(identities.get("dedicated_cgroup")),
            state_root=self.firecracker_state_root,
        )
        try:
            proc = self._ssh_bash(node, script)
        except (OSError, FileNotFoundError) as exc:
            return {
                "unavailable_reason": f"ssh_unavailable:{exc}"[:300],
                "node_name": node_name or None,
                "node_ip": node_ip or None,
                "accounting_boundary": "opensandbox_fast_host_firecracker",
                "cpu_usage_seconds_estimate": False,
            }
        text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        if proc.returncode != 0:
            return {
                "unavailable_reason": "fast_host_sample_ssh_failed",
                "ssh_rc": proc.returncode,
                "raw": text.strip()[:400],
                "node_name": node_name or None,
                "node_ip": node_ip or None,
                "accounting_boundary": "opensandbox_fast_host_firecracker",
                "cpu_usage_seconds_estimate": False,
            }
        kv = _parse_kv_output(proc.stdout or "")
        mode = kv.get("sample_mode") or ""
        node_label = node_name or node

        if mode == "cgroup_v2":
            cg_path = kv.get("cgroup_path") or str(identities.get("cgroup_path") or "")
            out: Dict[str, Any] = {
                "source": "opensandbox_fast_firecracker_cgroup_v2_ssh",
                "accounting_boundary": "opensandbox_fast_host_firecracker_cgroup",
                "cpu_usage_seconds_estimate": False,
                "cgroup_path": cg_path,
                "cgroup_identity": f"{sandbox_id}:{node_label}:{cg_path}",
                "dedicated_cgroup": True,
                "node_name": node_name or None,
                "node_ip": node_ip or None,
                "firecracker_pid": identities.get("firecracker_pid"),
            }
            if kv.get("usage_usec", "").isdigit():
                out["cpu_usage_seconds"] = int(kv["usage_usec"]) / 1_000_000.0
            if kv.get("memory_current", "").isdigit():
                out["memory_bytes"] = float(int(kv["memory_current"]))
            if "cpu_usage_seconds" in out or "memory_bytes" in out:
                return out
            return {
                **out,
                "unavailable_reason": "fast_host_cgroup_counters_missing",
                "raw": text.strip()[:400],
            }

        if mode == "proc_stat":
            active_pid = kv.get("fc_pid") or str(identities.get("firecracker_pid") or "")
            active_start = kv.get("fc_starttime") or str(
                identities.get("firecracker_starttime") or ""
            )
            if active_pid:
                identities["firecracker_pid"] = active_pid
                if active_start:
                    identities["firecracker_starttime"] = active_start
                identities["host_observed_before_delete"] = True
                handle.meta["fast_host_reclaim_identities"] = identities
            out = {
                "source": "opensandbox_fast_firecracker_proc_ssh",
                "accounting_boundary": "opensandbox_fast_host_firecracker_process",
                "cpu_usage_seconds_estimate": False,
                "cgroup_identity": (
                    f"{sandbox_id}:{node_label}:pid:{active_pid}:{active_start}"
                ),
                "dedicated_cgroup": False,
                "node_name": node_name or None,
                "node_ip": node_ip or None,
                "firecracker_pid": active_pid or None,
                "firecracker_starttime": active_start or None,
            }
            clk_tck = int(kv["clk_tck"]) if kv.get("clk_tck", "").isdigit() else 100
            if clk_tck <= 0:
                clk_tck = 100
            if kv.get("utime_ticks", "").isdigit() and kv.get("stime_ticks", "").isdigit():
                total_ticks = int(kv["utime_ticks"]) + int(kv["stime_ticks"])
                out["cpu_usage_seconds"] = total_ticks / float(clk_tck)
            if kv.get("vm_rss_kb", "").isdigit():
                rss_bytes = float(int(kv["vm_rss_kb"]) * 1024)
                out["memory_bytes"] = rss_bytes
                out["rss_bytes"] = rss_bytes
            if kv.get("smaps_pss_kb", "").isdigit():
                out["pss_bytes"] = float(int(kv["smaps_pss_kb"]) * 1024)
            if "cpu_usage_seconds" in out or "memory_bytes" in out:
                return out
            return {
                **out,
                "unavailable_reason": "fast_host_proc_counters_missing",
                "raw": text.strip()[:400],
            }

        return {
            "unavailable_reason": kv.get("unavailable_reason")
            or "fast_host_firecracker_sample_unavailable",
            "process_present": False if kv.get("fc_process_running") == "0" else None,
            "node_name": node_name or None,
            "node_ip": node_ip or None,
            "accounting_boundary": "opensandbox_fast_host_firecracker",
            "cpu_usage_seconds_estimate": False,
            "raw": text.strip()[:400],
        }

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        """Prefer host-side Firecracker CPU/memory counters over SDK guest estimates.

        During passive idle (`pause_transport`), never reconnect the SDK transport.
        """
        host = self._sample_host_firecracker_resources(handle)
        if "cpu_usage_seconds" in host or "memory_bytes" in host:
            return host
        if self._transport_paused and self._sandbox is None:
            return {
                **host,
                "source": "opensandbox_fast_passive_idle",
                "unavailable_reason": host.get("unavailable_reason")
                or "opensandbox_fast_host_metrics_unavailable_transport_paused",
            }
        guest = super().sample_resources(handle)
        return {
            **guest,
            "host_probe_unavailable_reason": host.get("unavailable_reason"),
            "note": (
                "Host Firecracker counters unavailable; falling back to labeled "
                "SDK guest estimate (not equivalent to host cumulative counters)."
            ),
        }

    def run_in_sandbox_django_validator(
        self, handle: LogicalHandle
    ) -> Dict[str, Any]:
        """Run the in-sandbox Django validator using the testbed conda Python when present."""
        script = (
            "PY=/opt/miniconda3/envs/testbed/bin/python; "
            'if [ ! -x "$PY" ]; then PY=python3; fi; '
            'PYTHONPATH="/testbed${PYTHONPATH:+:$PYTHONPATH}" exec "$PY" -c '
            + shlex.quote(IN_SANDBOX_DJANGO_VALIDATOR)
        )
        result = self._command_result(handle, ["sh", "-c", script])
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

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        # Capture host identities before SDK destroy removes the CR.
        identities = handle.meta.get("fast_host_reclaim_identities")
        if not isinstance(identities, Mapping) or not identities.get(
            "host_observed_before_delete"
        ):
            self._capture_fast_host_reclaim_identities(handle)
        # Allow teardown reconnect if an exception occurred mid-idle while paused.
        self._transport_paused = False
        return super().release_with_reclaim(handle)

    def _probe_fast_host_physical_reclaim(
        self, handle: LogicalHandle, identities: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Host-side Firecracker reclaim proof (process + dedicated cgroup absence).

        Returns:
          physically_reclaimed=True  only when pre-delete host identity was
                                     observed AND SSH confirms Firecracker
                                     process (and dedicated cgroup, if any)
                                     are absent.
          physically_reclaimed=False when Firecracker process or dedicated
                                     cgroup remains present after timeout.
          physically_reclaimed=None  when host identity was never observed
                                     before delete, node is missing, or SSH
                                     probe fails (acceptance stays BLOCKED).
        """
        _ = handle
        id_summary = {
            k: identities.get(k)
            for k in (
                "sandbox_id",
                "cr_uid",
                "vm_id",
                "node_name",
                "node_ip",
                "firecracker_pid",
                "cgroup_path",
                "dedicated_cgroup",
                "probe_status",
                "host_observed_before_delete",
            )
        }
        node = str(identities.get("node_ip") or identities.get("node_name") or "")
        if not node:
            return {
                "physically_reclaimed": None,
                "cgroup_present": None,
                "process_present": None,
                "unavailable_reason": "fast_host_node_missing_for_reclaim_probe",
                "identities": id_summary,
            }
        if not identities.get("host_observed_before_delete"):
            return {
                "physically_reclaimed": None,
                "cgroup_present": None,
                "process_present": None,
                "unavailable_reason": "fast_host_identity_not_observed_before_delete",
                "identities": id_summary,
            }

        dedicated = bool(identities.get("dedicated_cgroup"))
        deadline = self._clock() + self.reclaim_timeout_s
        last_probe: Dict[str, Any] = {}
        while True:
            last_probe = self._probe_host_presence_once(identities)
            if not last_probe.get("probe_ok"):
                return {
                    "physically_reclaimed": None,
                    "cgroup_present": None,
                    "process_present": None,
                    "unavailable_reason": last_probe.get("unavailable_reason")
                    or "ssh_or_host_probe_failure",
                    "ssh_rc": last_probe.get("ssh_rc"),
                    "probe_stderr": last_probe.get("probe_stderr"),
                    "identities": id_summary,
                }
            proc_present = last_probe.get("process_present")
            cg_present = last_probe.get("cgroup_present")
            still_present = (proc_present is True) or (
                dedicated and cg_present is True
            )
            if not still_present and proc_present is False and (
                not dedicated or cg_present is False
            ):
                return {
                    "physically_reclaimed": True,
                    "process_present": False,
                    "cgroup_present": False if dedicated else None,
                    "dedicated_cgroup": dedicated,
                    "vm_state_dir_present": last_probe.get("vm_state_dir_present"),
                    "identities": id_summary,
                }
            if self._clock() >= deadline:
                return {
                    "physically_reclaimed": False,
                    "process_present": proc_present,
                    "matched_pid": last_probe.get("matched_pid"),
                    "cgroup_present": cg_present,
                    "dedicated_cgroup": dedicated,
                    "vm_state_dir_present": last_probe.get("vm_state_dir_present"),
                    "unavailable_reason": "fast_host_firecracker_still_present",
                    "identities": id_summary,
                }
            self._sleeper(1)

    def _probe_physical_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        sandbox_id = str(handle.meta["sandbox_id"])
        namespace = str(handle.meta.get("namespace", self.namespace))
        identities = handle.meta.get("fast_host_reclaim_identities") or (
            self._capture_fast_host_reclaim_identities(handle)
        )
        result: Dict[str, Any] = {
            "logical_deleted": False,
            "physically_reclaimed": None,
            "probe": "fast_sandbox_cr_notfound_plus_host_firecracker_probe",
            "physical_boundary": "fast_firecracker_guest_process_or_cgroup",
            "host_identities": identities,
        }
        deadline = self._clock() + self.reclaim_timeout_s
        last_error = ""
        while self._clock() < deadline:
            try:
                got = self._kubectl(
                    "get",
                    "sandboxes.sandbox.fast.io",
                    sandbox_id,
                    "-n",
                    namespace,
                    check=False,
                )
            except (OSError, FileNotFoundError) as exc:
                result["physically_reclaimed"] = None
                result["unavailable_reason"] = f"kubectl_unavailable:{exc}"
                return result
            if kubectl_not_found(got):
                result["logical_deleted"] = True
                host = self._probe_fast_host_physical_reclaim(handle, identities)
                result["host_reclaim_probe"] = host
                # Do not fabricate reclaim: CR Gone alone is never sufficient.
                result["physically_reclaimed"] = host.get("physically_reclaimed")
                result["process_present"] = host.get("process_present")
                result["cgroup_present"] = host.get("cgroup_present")
                if result["physically_reclaimed"] is not True:
                    result["unavailable_reason"] = host.get(
                        "unavailable_reason"
                    ) or "fast_guest_host_cgroup_reclaim_not_probed"
                return result
            if got.returncode != 0:
                last_error = (got.stderr or got.stdout or "").strip()[:500]
            self._sleeper(1)
        result["physically_reclaimed"] = False
        result["error"] = last_error or "Fast Sandbox CR still present"
        return result
