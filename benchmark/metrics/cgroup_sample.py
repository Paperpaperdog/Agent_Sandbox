"""Read pod cgroup v2 CPU/memory counters via node SSH (no Metrics API)."""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence


_QOS_DIRS = ("guaranteed", "burstable", "besteffort")


def _run(cmd: Sequence[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(cmd), check=check, capture_output=True, text=True)


def kubectl_json(kubectl_cmd: Sequence[str], *args: str) -> Optional[Dict[str, Any]]:
    proc = _run([*kubectl_cmd, *args, "-o", "json"], check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def resolve_pod_placement(
    kubectl_cmd: Sequence[str], namespace: str, pod: str
) -> Dict[str, Any]:
    data = kubectl_json(kubectl_cmd, "get", "pod", pod, "-n", namespace)
    if not data:
        return {"unavailable_reason": "pod_get_failed", "namespace": namespace, "pod": pod}
    meta = data.get("metadata") or {}
    status = data.get("status") or {}
    node = status.get("hostIP") or ""
    # Prefer InternalIP of the node name when hostIP missing.
    node_name = status.get("host") or (data.get("spec") or {}).get("nodeName") or ""
    if not node and node_name:
        nd = kubectl_json(kubectl_cmd, "get", "node", node_name)
        for addr in ((nd or {}).get("status") or {}).get("addresses") or []:
            if addr.get("type") == "InternalIP":
                node = addr.get("address") or ""
                break
    return {
        "namespace": namespace,
        "pod": pod,
        "uid": meta.get("uid") or "",
        "node_name": node_name,
        "node_ip": node,
        "phase": status.get("phase") or "",
        "qos": ((data.get("status") or {}).get("qosClass") or "").lower(),
    }


def ssh_bash(node: str, script: str, ssh_user: str = "root") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "LogLevel=ERROR",
            f"{ssh_user}@{node}",
            "bash",
            "-s",
        ],
        input=script,
        capture_output=True,
        text=True,
        check=False,
    )


def read_pod_cgroup_counters(
    *,
    node: str,
    pod_uid: str,
    ssh_user: str = "root",
) -> Dict[str, Any]:
    """Return cumulative cpu_usage_seconds and memory_bytes from the pod cgroup."""
    if not node or not pod_uid:
        return {"unavailable_reason": "missing_node_or_uid"}
    # Prefer pod-level cgroup (sums containers).
    # Note: do not use bash var name UID (readonly in bash).
    script = f"""set -euo pipefail
POD_UID='{pod_uid}'
for candidate in \
  "/sys/fs/cgroup/kubepods/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/guaranteed/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/burstable/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/besteffort/pod$POD_UID"
do
  if [[ -d "$candidate" ]]; then
    echo "path=$candidate"
    if [[ -f "$candidate/cpu.stat" ]]; then
      usage=$(awk '/^usage_usec /{{print $2}}' "$candidate/cpu.stat")
      echo "usage_usec=$usage"
    fi
    if [[ -f "$candidate/memory.current" ]]; then
      echo "memory_current=$(cat "$candidate/memory.current")"
    fi
    exit 0
  fi
done
echo "unavailable_reason=cgroup_path_not_found"
exit 0
"""
    proc = ssh_bash(node, script, ssh_user=ssh_user)
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if "unavailable_reason=cgroup_path_not_found" in text:
        return {"unavailable_reason": "cgroup_path_not_found", "raw": text[:500]}
    usage_m = re.search(r"usage_usec=(\d+)", text)
    mem_m = re.search(r"memory_current=(\d+)", text)
    path_m = re.search(r"path=(\S+)", text)
    if not usage_m and not mem_m:
        return {
            "unavailable_reason": "cgroup_read_failed",
            "ssh_rc": proc.returncode,
            "raw": text[:500],
        }
    cgroup_path = path_m.group(1) if path_m else ""
    out: Dict[str, Any] = {
        "source": "cgroup_v2_ssh",
        "cgroup_path": cgroup_path,
        "cgroup_identity": f"{pod_uid}:{cgroup_path}" if cgroup_path else str(pod_uid),
        "uid": pod_uid,
    }
    if usage_m:
        out["cpu_usage_seconds"] = int(usage_m.group(1)) / 1_000_000.0
    if mem_m:
        out["memory_bytes"] = float(mem_m.group(1))
    return out


def sample_native_pod_resources(
    kubectl_cmd: Sequence[str],
    namespace: str,
    pod: str,
    ssh_user: str = "root",
) -> Dict[str, Any]:
    place = resolve_pod_placement(kubectl_cmd, namespace, pod)
    if place.get("unavailable_reason"):
        return place
    node = place.get("node_ip") or place.get("node_name") or ""
    counters = read_pod_cgroup_counters(node=str(node), pod_uid=str(place.get("uid") or ""), ssh_user=ssh_user)
    return {**place, **counters}


def cgroup_path_exists(
    node: str, pod_uid: str, ssh_user: str = "root"
) -> bool:
    """Return True iff the pod cgroup directory is present.

    Prefer :func:`probe_pod_cgroup_reclaim` when SSH failures must not be
    interpreted as reclaim success.
    """
    probe = probe_pod_cgroup_reclaim(node, pod_uid, ssh_user=ssh_user)
    return bool(probe.get("cgroup_present"))


def probe_pod_cgroup_reclaim(
    node: str, pod_uid: str, ssh_user: str = "root"
) -> Dict[str, Any]:
    """Passive reclaim probe: distinguish absent cgroup vs SSH/API failure.

    Returns:
      physically_reclaimed: True if cgroup absent, False if present,
        None if evidence unavailable.
      cgroup_present: True/False/None
      unavailable_reason: set when evidence cannot be established
    """
    if not node or not pod_uid:
        return {
            "physically_reclaimed": None,
            "cgroup_present": None,
            "unavailable_reason": "missing_node_or_uid_for_cgroup_check",
        }
    script = f"""set -euo pipefail
POD_UID='{pod_uid}'
for candidate in \
  "/sys/fs/cgroup/kubepods/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/guaranteed/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/burstable/pod$POD_UID" \
  "/sys/fs/cgroup/kubepods/besteffort/pod$POD_UID"
do
  if [[ -d "$candidate" ]]; then
    echo "cgroup_present=1"
    echo "path=$candidate"
    exit 0
  fi
done
echo "cgroup_present=0"
exit 0
"""
    proc = ssh_bash(node, script, ssh_user=ssh_user)
    text = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    if proc.returncode != 0:
        return {
            "physically_reclaimed": None,
            "cgroup_present": None,
            "unavailable_reason": "ssh_or_probe_failure",
            "ssh_rc": proc.returncode,
            "probe_stderr": text.strip()[:300],
        }
    if "cgroup_present=1" in text:
        path_m = re.search(r"path=(\S+)", text)
        return {
            "physically_reclaimed": False,
            "cgroup_present": True,
            "cgroup_path": path_m.group(1) if path_m else "",
        }
    if "cgroup_present=0" in text:
        return {
            "physically_reclaimed": True,
            "cgroup_present": False,
        }
    return {
        "physically_reclaimed": None,
        "cgroup_present": None,
        "unavailable_reason": "ssh_or_probe_failure",
        "probe_stderr": text.strip()[:300],
    }
