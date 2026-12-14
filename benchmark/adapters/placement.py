"""Reproducible Scenario A workload placement on the intended worker node.

OpenSandbox Batch historically landed on the control-plane because the default
BatchSandbox template includes ``tolerations: [{operator: Exists}]``. Native
Pod / Agent Sandbox / Substrate worker pods lacked that toleration and stayed
on the untainted worker. This module pins all four VM platforms via
``nodeSelector: kubernetes.io/hostname=<worker>`` and verifies actual placement.
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any, Mapping, MutableMapping, Optional, Sequence


ENV_WORKLOAD_NODE = "SCENARIO_A_WORKLOAD_NODE"
HOSTNAME_LABEL = "kubernetes.io/hostname"
CONTROL_PLANE_LABEL = "node-role.kubernetes.io/control-plane"


def is_control_plane_node(node: Mapping[str, Any]) -> bool:
    labels = (node.get("metadata") or {}).get("labels") or {}
    return CONTROL_PLANE_LABEL in labels


def node_name(node: Mapping[str, Any]) -> str:
    return str((node.get("metadata") or {}).get("name") or "")


def select_workload_node(
    nodes_json: Mapping[str, Any],
    *,
    preferred: str = "",
) -> str:
    """Pick the intended worker for Scenario A VM-stratum workloads.

    Preference order:
    1. Explicit non-empty ``preferred`` (must exist and not be control-plane)
    2. First Ready non-control-plane node
    """
    items = list(nodes_json.get("items") or [])
    by_name = {node_name(n): n for n in items if node_name(n)}
    pref = str(preferred or "").strip()
    if pref:
        node = by_name.get(pref)
        if node is None:
            raise ValueError(f"SCENARIO_A_WORKLOAD_NODE={pref!r} not found in cluster")
        if is_control_plane_node(node):
            raise ValueError(
                f"SCENARIO_A_WORKLOAD_NODE={pref!r} is a control-plane node; "
                "pin workloads to a worker"
            )
        return pref
    workers = [
        n
        for n in items
        if node_name(n)
        and not is_control_plane_node(n)
        and _node_ready(n)
    ]
    if not workers:
        raise ValueError("no Ready non-control-plane worker nodes available")
    return node_name(workers[0])


def _node_ready(node: Mapping[str, Any]) -> bool:
    for cond in (node.get("status") or {}).get("conditions") or []:
        if cond.get("type") == "Ready":
            return str(cond.get("status") or "") == "True"
    return False


def resolve_workload_node(
    *,
    preferred: Optional[str] = None,
    kubectl_cmd: Optional[Sequence[str]] = None,
    nodes_json: Optional[Mapping[str, Any]] = None,
) -> str:
    """Resolve the campaign worker node from env, arg, or live kubectl."""
    pref = (
        preferred
        if preferred is not None
        else str(os.environ.get(ENV_WORKLOAD_NODE) or "").strip()
    )
    if nodes_json is None:
        cmd = list(kubectl_cmd or ["kubectl"]) + ["get", "nodes", "-o", "json"]
        out = subprocess.check_output(cmd, text=True)
        nodes_json = json.loads(out)
    return select_workload_node(nodes_json, preferred=pref)


def node_selector_for(worker: str) -> dict[str, str]:
    worker = str(worker or "").strip()
    if not worker:
        raise ValueError("worker node name must not be empty")
    return {HOSTNAME_LABEL: worker}


def apply_node_selector(
    pod_spec: MutableMapping[str, Any],
    worker: str,
) -> dict[str, str]:
    """Merge hostname nodeSelector into a Pod / podTemplate spec."""
    selector = node_selector_for(worker)
    existing = dict(pod_spec.get("nodeSelector") or {})
    existing.update(selector)
    pod_spec["nodeSelector"] = existing
    return selector


def batchsandbox_template_yaml(worker: str) -> str:
    """OpenSandbox BatchSandbox base template without control-plane toleration.

    The chart default embeds ``tolerations: [{operator: Exists}]``, which is
    why Batch pods scheduled onto the tainted control-plane while Guaranteed
    NP/AS pods stayed on the worker. Scenario A overlays this template.
    """
    worker = str(worker or "").strip()
    if not worker:
        raise ValueError("worker node name must not be empty")
    return (
        "# Scenario A BatchSandbox template — pin to worker; no Exists toleration\n"
        "metadata:\n"
        "spec:\n"
        "  replicas: 1\n"
        "  template:\n"
        "    spec:\n"
        "      restartPolicy: Never\n"
        "      nodeSelector:\n"
        f"        {HOSTNAME_LABEL}: {worker}\n"
    )


def qos_class(requests: Mapping[str, str], limits: Mapping[str, str]) -> str:
    """Classify Guaranteed / Burstable / BestEffort from request/limit maps."""
    req = {k: str(v).strip() for k, v in requests.items() if str(v).strip()}
    lim = {k: str(v).strip() for k, v in limits.items() if str(v).strip()}
    if not req and not lim:
        return "BestEffort"
    if req and lim and set(req) == set(lim) and all(req[k] == lim[k] for k in req):
        return "Guaranteed"
    return "Burstable"


def verify_placement(
    *,
    actual_node: str,
    expected_node: str,
    platform: str,
) -> None:
    actual = str(actual_node or "").strip()
    expected = str(expected_node or "").strip()
    if not expected:
        raise ValueError("expected_node must not be empty")
    if actual != expected:
        raise RuntimeError(
            f"{platform} placed on {actual!r}, expected worker {expected!r}"
        )


def inspect_pod_resources(pod: Mapping[str, Any]) -> dict[str, Any]:
    """Summarize requests, limits, QoS, and node for placement preflight."""
    spec = pod.get("spec") or {}
    status = pod.get("status") or {}
    containers = list(spec.get("containers") or [])
    requests: dict[str, str] = {}
    limits: dict[str, str] = {}
    for container in containers:
        res = container.get("resources") or {}
        for k, v in (res.get("requests") or {}).items():
            requests[str(k)] = str(v)
        for k, v in (res.get("limits") or {}).items():
            limits[str(k)] = str(v)
    qos = str(status.get("qosClass") or qos_class(requests, limits))
    return {
        "node_name": str(spec.get("nodeName") or ""),
        "node_selector": dict(spec.get("nodeSelector") or {}),
        "requests": requests,
        "limits": limits,
        "qos": qos,
        "phase": str(status.get("phase") or ""),
    }
