#!/usr/bin/env python3
"""Capacity preflight for Scenario A VM-stratum workloads.

Ensures a worker has enough *allocatable − requested* memory to schedule the
Guaranteed 4Gi sandbox (plus optional margin) before Agent Sandbox / Batch runs.
Also reports OpenSandbox control-plane replica/request posture when present.

Pure helpers are unit-tested; kubectl I/O is optional via --kubectl.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Any


def parse_k8s_quantity_to_bytes(value: str) -> int:
    """Parse common Kubernetes memory quantities into bytes."""
    s = str(value).strip()
    if not s or s == "0":
        return 0
    units = {
        "Ki": 1024,
        "Mi": 1024**2,
        "Gi": 1024**3,
        "Ti": 1024**4,
        "k": 1000,
        "M": 1000**2,
        "G": 1000**3,
        "T": 1000**4,
    }
    for suffix, mult in sorted(units.items(), key=lambda kv: -len(kv[0])):
        if s.endswith(suffix):
            return int(float(s[: -len(suffix)]) * mult)
    return int(s)


@dataclass(frozen=True)
class CapacityVerdict:
    ok: bool
    allocatable_bytes: int
    requested_bytes: int
    free_bytes: int
    required_bytes: int
    free_gi: float
    required_gi: float
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_memory_capacity(
    *,
    allocatable_bytes: int,
    requested_bytes: int,
    required_bytes: int,
) -> CapacityVerdict:
    free = allocatable_bytes - requested_bytes
    reasons: list[str] = []
    if allocatable_bytes <= 0:
        reasons.append("allocatable_memory_non_positive")
    if free < required_bytes:
        reasons.append(
            f"insufficient_free_memory: free={free} required={required_bytes}"
        )
    return CapacityVerdict(
        ok=not reasons,
        allocatable_bytes=allocatable_bytes,
        requested_bytes=requested_bytes,
        free_bytes=free,
        required_bytes=required_bytes,
        free_gi=free / (1024**3),
        required_gi=required_bytes / (1024**3),
        reasons=tuple(reasons),
    )


def sum_pod_memory_requests_on_node(pods_json: dict[str, Any], node_name: str) -> int:
    total = 0
    for pod in pods_json.get("items") or []:
        spec = pod.get("spec") or {}
        if spec.get("nodeName") != node_name:
            continue
        phase = (pod.get("status") or {}).get("phase")
        if phase in ("Succeeded", "Failed"):
            continue
        for container in spec.get("containers") or []:
            req = ((container.get("resources") or {}).get("requests") or {}).get(
                "memory", "0"
            )
            total += parse_k8s_quantity_to_bytes(req)
    return total


def opensandbox_control_plane_summary(pods_json: dict[str, Any]) -> dict[str, Any]:
    """Summarize opensandbox-system gateway/server request footprint."""
    by_deploy: dict[str, dict[str, Any]] = {}
    for pod in pods_json.get("items") or []:
        meta = pod.get("metadata") or {}
        if meta.get("namespace") != "opensandbox-system":
            continue
        phase = (pod.get("status") or {}).get("phase")
        if phase in ("Succeeded", "Failed"):
            continue
        labels = meta.get("labels") or {}
        name = (
            labels.get("app.kubernetes.io/name")
            or labels.get("control-plane")
            or meta.get("name", "unknown")
        )
        mem = 0
        for container in (pod.get("spec") or {}).get("containers") or []:
            req = ((container.get("resources") or {}).get("requests") or {}).get(
                "memory", "0"
            )
            mem += parse_k8s_quantity_to_bytes(req)
        entry = by_deploy.setdefault(name, {"replicas": 0, "request_bytes_total": 0})
        entry["replicas"] += 1
        entry["request_bytes_total"] += mem
    return by_deploy


def _kubectl_json(args: list[str]) -> dict[str, Any]:
    out = subprocess.check_output(["kubectl", *args, "-o", "json"], text=True)
    return json.loads(out)


def run_live_preflight(
    *,
    required_bytes: int,
    kubeconfig: str | None = None,
) -> dict[str, Any]:
    env_args: list[str] = []
    # kubeconfig is via env for kubectl; callers set KUBECONFIG.
    _ = kubeconfig
    nodes = _kubectl_json(["get", "nodes"])
    workers = [
        n
        for n in nodes.get("items") or []
        if "node-role.kubernetes.io/control-plane"
        not in ((n.get("metadata") or {}).get("labels") or {})
    ]
    if not workers:
        return {"ok": False, "error": "no_worker_nodes"}
    reports = []
    overall_ok = True
    for node in workers:
        meta = node.get("metadata") or {}
        name = meta.get("name", "")
        alloc = ((node.get("status") or {}).get("allocatable") or {}).get(
            "memory", "0"
        )
        alloc_b = parse_k8s_quantity_to_bytes(alloc)
        pods = _kubectl_json(["get", "pods", "-A", "--field-selector", f"spec.nodeName={name}"])
        req_b = sum_pod_memory_requests_on_node(pods, name)
        verdict = evaluate_memory_capacity(
            allocatable_bytes=alloc_b,
            requested_bytes=req_b,
            required_bytes=required_bytes,
        )
        overall_ok = overall_ok and verdict.ok
        reports.append(
            {
                "node": name,
                "verdict": verdict.to_dict(),
                "opensandbox_control_plane": opensandbox_control_plane_summary(pods),
            }
        )
    return {
        "ok": overall_ok,
        "required_bytes": required_bytes,
        "workers": reports,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--required-memory",
        default="4Gi",
        help="Minimum free memory required on each worker (default 4Gi)",
    )
    parser.add_argument(
        "--margin-memory",
        default="512Mi",
        help="Extra free memory margin beyond required (default 512Mi)",
    )
    parser.add_argument(
        "--kubectl",
        action="store_true",
        help="Query the live cluster via kubectl",
    )
    parser.add_argument(
        "--json-in",
        type=argparse.FileType("r"),
        help="Offline mode: JSON with allocatable_bytes, requested_bytes",
    )
    args = parser.parse_args(argv)

    required = parse_k8s_quantity_to_bytes(args.required_memory) + parse_k8s_quantity_to_bytes(
        args.margin_memory
    )

    if args.json_in:
        data = json.load(args.json_in)
        verdict = evaluate_memory_capacity(
            allocatable_bytes=int(data["allocatable_bytes"]),
            requested_bytes=int(data["requested_bytes"]),
            required_bytes=required,
        )
        doc = {"ok": verdict.ok, "verdict": verdict.to_dict()}
        json.dump(doc, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0 if verdict.ok else 2

    if not args.kubectl:
        parser.error("provide --kubectl or --json-in")

    doc = run_live_preflight(required_bytes=required)
    json.dump(doc, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if doc.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
