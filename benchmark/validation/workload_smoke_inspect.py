#!/usr/bin/env python3
"""Inspect live smoke pods: placement, requests/limits, QoS (all containers).

Used during authorized live smoke before the unbroken eight-cell matrix.
Does not create workloads. Never prints secrets.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any, Optional, Sequence

from benchmark.adapters.placement import (
    ENV_WORKLOAD_NODE,
    inspect_pod_resources,
    verify_placement,
)


def _kubectl_json(args: Sequence[str], *, kubectl: Sequence[str] = ("kubectl",)) -> dict[str, Any]:
    out = subprocess.check_output([*kubectl, *args, "-o", "json"], text=True)
    return json.loads(out)


def inspect_named_pod(
    *,
    namespace: str,
    name: str,
    expected_node: str = "",
    platform: str = "smoke",
    kubectl: Sequence[str] = ("kubectl",),
) -> dict[str, Any]:
    pod = _kubectl_json(
        ["-n", namespace, "get", "pod", name],
        kubectl=kubectl,
    )
    summary = inspect_pod_resources(pod)
    summary["namespace"] = namespace
    summary["pod"] = name
    summary["expected_node"] = expected_node
    placement_ok = True
    placement_error = ""
    if expected_node:
        try:
            verify_placement(
                actual_node=str(summary.get("node_name") or ""),
                expected_node=expected_node,
                platform=platform,
            )
        except RuntimeError as exc:
            placement_ok = False
            placement_error = str(exc)
    summary["placement_ok"] = placement_ok
    if placement_error:
        summary["placement_error"] = placement_error
    # Highlight containers missing matched cpu/memory request==limit.
    mismatched = [
        row["name"]
        for row in summary.get("containers") or []
        if row.get("qos_contribution") != "Guaranteed"
    ]
    summary["non_guaranteed_containers"] = mismatched
    summary["ok"] = bool(
        placement_ok
        and summary.get("phase") == "Running"
        and summary.get("qos") == "Guaranteed"
    )
    return summary


def inspect_from_json(pod: dict[str, Any], *, expected_node: str = "", platform: str = "smoke") -> dict[str, Any]:
    summary = inspect_pod_resources(pod)
    meta = pod.get("metadata") or {}
    summary["namespace"] = str(meta.get("namespace") or "")
    summary["pod"] = str(meta.get("name") or "")
    summary["expected_node"] = expected_node
    placement_ok = True
    if expected_node:
        try:
            verify_placement(
                actual_node=str(summary.get("node_name") or ""),
                expected_node=expected_node,
                platform=platform,
            )
        except RuntimeError as exc:
            placement_ok = False
            summary["placement_error"] = str(exc)
    summary["placement_ok"] = placement_ok
    mismatched = [
        row["name"]
        for row in summary.get("containers") or []
        if row.get("qos_contribution") != "Guaranteed"
    ]
    summary["non_guaranteed_containers"] = mismatched
    summary["ok"] = bool(
        placement_ok
        and (summary.get("phase") in ("Running", "") or not summary.get("phase"))
        and summary.get("qos") == "Guaranteed"
    )
    return summary


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", default="")
    parser.add_argument("--pod", default="")
    parser.add_argument(
        "--expected-node",
        default="",
        help=f"Intended worker (default: ${ENV_WORKLOAD_NODE} or empty)",
    )
    parser.add_argument("--platform", default="smoke")
    parser.add_argument(
        "--json-in",
        type=argparse.FileType("r"),
        help="Offline Pod JSON fixture",
    )
    parser.add_argument("--kubectl", action="store_true")
    args = parser.parse_args(argv)

    expected = args.expected_node.strip()
    if not expected:
        import os

        expected = str(os.environ.get(ENV_WORKLOAD_NODE) or "").strip()

    if args.json_in:
        pod = json.load(args.json_in)
        doc = inspect_from_json(pod, expected_node=expected, platform=args.platform)
        json.dump(doc, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0 if doc.get("ok") else 2

    if not args.kubectl:
        parser.error("provide --kubectl or --json-in")
    if not args.namespace or not args.pod:
        parser.error("--namespace and --pod required with --kubectl")

    doc = inspect_named_pod(
        namespace=args.namespace,
        name=args.pod,
        expected_node=expected,
        platform=args.platform,
    )
    json.dump(doc, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if doc.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
