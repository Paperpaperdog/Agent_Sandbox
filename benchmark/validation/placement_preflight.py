#!/usr/bin/env python3
"""Placement + OpenSandbox credential preflight for Scenario A VM stratum.

Checks:
1. Intended worker is Ready and not control-plane
2. Worker has enough free memory (delegates quantity math to capacity helpers)
3. OpenSandbox credentials are present/non-empty when Batch/Fast are selected
4. Optional: apply BatchSandbox template overlay (no Exists toleration + node pin)

Does not print credential values.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from benchmark.adapters.placement import (
    ENV_WORKLOAD_NODE,
    HOSTNAME_LABEL,
    batchsandbox_template_yaml,
    evaluate_batch_template_text,
    evaluate_worker_schedulable,
    is_control_plane_node,
    node_name,
    resolve_workload_node,
    select_workload_node,
)
from benchmark.runtime_env import (
    OPENSANDBOX_PLATFORMS,
    require_opensandbox_credentials,
)
from benchmark.validation.capacity_preflight import (
    evaluate_memory_capacity,
    parse_k8s_quantity_to_bytes,
    sum_pod_memory_requests_on_node,
)


TEMPLATE_CM = "scenario-a-batchsandbox-template"
TEMPLATE_KEY = "example.batchsandbox-template.yaml"
TEMPLATE_MOUNT = "/etc/opensandbox/example.batchsandbox-template.yaml"
SYSTEM_NS = "opensandbox-system"
SERVER_DEPLOY = "opensandbox-server"


def _kubectl_json(args: Sequence[str], *, kubectl: Sequence[str] = ("kubectl",)) -> dict[str, Any]:
    out = subprocess.check_output([*kubectl, *args, "-o", "json"], text=True)
    return json.loads(out)


def evaluate_credential_preflight(
    platforms: Sequence[str],
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    selected = [str(p).strip() for p in platforms if str(p).strip()]
    needs = bool(set(selected) & OPENSANDBOX_PLATFORMS)
    try:
        require_opensandbox_credentials(selected, environ=environ)
        return {
            "ok": True,
            "required": needs,
            "platforms": selected,
            "missing": [],
        }
    except ValueError as exc:
        msg = str(exc)
        missing = []
        if "OPEN_SANDBOX_API_KEY" in msg:
            missing.append("OPEN_SANDBOX_API_KEY")
        if "OPEN_SANDBOX_DOMAIN" in msg:
            missing.append("OPEN_SANDBOX_DOMAIN")
        return {
            "ok": False,
            "required": needs,
            "platforms": selected,
            "missing": missing,
            "error": "opensandbox_credentials_missing_or_empty",
        }


def evaluate_placement_preflight(
    nodes_json: Mapping[str, Any],
    pods_json: Mapping[str, Any],
    *,
    preferred: str = "",
    required_bytes: int,
) -> dict[str, Any]:
    reasons: list[str] = []
    try:
        worker = select_workload_node(nodes_json, preferred=preferred)
    except ValueError as exc:
        return {"ok": False, "reasons": [str(exc)], "worker": None}

    node = next(
        (n for n in (nodes_json.get("items") or []) if node_name(n) == worker),
        None,
    )
    if node is None:
        return {"ok": False, "reasons": ["worker_missing_after_select"], "worker": worker}

    sched = evaluate_worker_schedulable(node)
    if not sched.get("ok"):
        reasons.extend(str(r) for r in (sched.get("reasons") or []))

    alloc = ((node.get("status") or {}).get("allocatable") or {}).get("memory", "0")
    alloc_b = parse_k8s_quantity_to_bytes(alloc)
    req_b = sum_pod_memory_requests_on_node(pods_json, worker)
    verdict = evaluate_memory_capacity(
        allocatable_bytes=alloc_b,
        requested_bytes=req_b,
        required_bytes=required_bytes,
    )
    if not verdict.ok:
        reasons.extend(verdict.reasons)

    cp_nodes = [
        node_name(n)
        for n in (nodes_json.get("items") or [])
        if is_control_plane_node(n) and node_name(n)
    ]
    return {
        "ok": not reasons,
        "worker": worker,
        "worker_schedulable": sched,
        "control_plane_nodes": cp_nodes,
        "capacity": verdict.to_dict(),
        "reasons": reasons,
        "note": (
            "OpenSandbox default BatchSandbox template uses tolerations "
            "operator=Exists, which historically allowed Batch pods onto the "
            "control-plane while NP/AS/Substrate stayed on the worker."
        ),
    }


def apply_batchsandbox_template_overlay(
    worker: str,
    *,
    kubectl: Sequence[str] = ("kubectl",),
    system_namespace: str = SYSTEM_NS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Mount a worker-pinned BatchSandbox template over the chart default path."""
    yaml_text = batchsandbox_template_yaml(worker)
    result: dict[str, Any] = {
        "worker": worker,
        "configmap": TEMPLATE_CM,
        "mount_path": TEMPLATE_MOUNT,
        "applied": False,
        "dry_run": dry_run,
    }
    if dry_run:
        result["template_preview_lines"] = len(yaml_text.splitlines())
        result["applied"] = True
        return result

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / TEMPLATE_KEY
        path.write_text(yaml_text, encoding="utf-8")
        rendered = subprocess.run(
            [
                *kubectl,
                "-n",
                system_namespace,
                "create",
                "configmap",
                TEMPLATE_CM,
                f"--from-file={TEMPLATE_KEY}={path}",
                "-o",
                "yaml",
                "--dry-run=client",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        subprocess.run(
            [*kubectl, "apply", "-f", "-"],
            input=rendered.stdout,
            text=True,
            check=True,
            capture_output=True,
        )

    # Ensure volume + mount exist (idempotent strategic merge via kubectl patch).
    deploy = _kubectl_json(
        ["-n", system_namespace, "get", "deploy", SERVER_DEPLOY],
        kubectl=kubectl,
    )
    volumes = list(((deploy.get("spec") or {}).get("template") or {}).get("spec", {}).get("volumes") or [])
    mounts = list(
        ((((deploy.get("spec") or {}).get("template") or {}).get("spec") or {})
        .get("containers") or [{}])[0]
        .get("volumeMounts")
        or []
    )
    need_vol = not any(v.get("name") == "scenario-a-batch-tpl" for v in volumes)
    need_mount = not any(
        m.get("name") == "scenario-a-batch-tpl" and m.get("mountPath") == TEMPLATE_MOUNT
        for m in mounts
    )
    patch: dict[str, Any] = {"spec": {"template": {"spec": {}}}}
    if need_vol:
        patch["spec"]["template"]["spec"]["volumes"] = volumes + [
            {
                "name": "scenario-a-batch-tpl",
                "configMap": {"name": TEMPLATE_CM},
            }
        ]
    if need_mount:
        containers = list(
            (((deploy.get("spec") or {}).get("template") or {}).get("spec") or {}).get(
                "containers"
            )
            or []
        )
        if not containers:
            raise RuntimeError(f"{SERVER_DEPLOY} has no containers")
        c0 = dict(containers[0])
        c0["volumeMounts"] = mounts + [
            {
                "name": "scenario-a-batch-tpl",
                "mountPath": TEMPLATE_MOUNT,
                "subPath": TEMPLATE_KEY,
                "readOnly": True,
            }
        ]
        containers[0] = c0
        patch["spec"]["template"]["spec"]["containers"] = containers
        # When only mount changes we still need volumes key if we already set it;
        # if volume already present, leave volumes alone.
        if not need_vol:
            patch["spec"]["template"]["spec"].pop("volumes", None)

    if need_vol or need_mount:
        subprocess.run(
            [
                *kubectl,
                "-n",
                system_namespace,
                "patch",
                "deploy",
                SERVER_DEPLOY,
                "--type=strategic",
                "-p",
                json.dumps(patch),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                *kubectl,
                "-n",
                system_namespace,
                "rollout",
                "status",
                f"deploy/{SERVER_DEPLOY}",
                "--timeout=180s",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    result["applied"] = True
    result["volume_added"] = need_vol
    result["mount_added"] = need_mount
    result["verification"] = verify_batchsandbox_template_overlay(
        worker, kubectl=kubectl, system_namespace=system_namespace
    )
    if not result["verification"].get("ok"):
        result["applied"] = False
    return result


def verify_batchsandbox_template_overlay(
    worker: str,
    *,
    kubectl: Sequence[str] = ("kubectl",),
    system_namespace: str = SYSTEM_NS,
) -> dict[str, Any]:
    """Confirm ConfigMap content + server mount after overlay apply."""
    reasons: list[str] = []
    try:
        cm = _kubectl_json(
            ["-n", system_namespace, "get", "configmap", TEMPLATE_CM],
            kubectl=kubectl,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "reasons": [f"configmap_get_failed:{type(exc).__name__}"],
        }
    data = (cm.get("data") or {}).get(TEMPLATE_KEY) or ""
    content = evaluate_batch_template_text(data, worker)
    if not content.get("ok"):
        reasons.extend(content.get("reasons") or [])

    try:
        deploy = _kubectl_json(
            ["-n", system_namespace, "get", "deploy", SERVER_DEPLOY],
            kubectl=kubectl,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "content": content,
            "reasons": reasons + [f"deploy_get_failed:{type(exc).__name__}"],
        }
    spec = ((deploy.get("spec") or {}).get("template") or {}).get("spec") or {}
    volumes = list(spec.get("volumes") or [])
    mounts = list((spec.get("containers") or [{}])[0].get("volumeMounts") or [])
    has_vol = any(v.get("name") == "scenario-a-batch-tpl" for v in volumes)
    has_mount = any(
        m.get("name") == "scenario-a-batch-tpl" and m.get("mountPath") == TEMPLATE_MOUNT
        for m in mounts
    )
    if not has_vol:
        reasons.append("deploy_missing_template_volume")
    if not has_mount:
        reasons.append("deploy_missing_template_mount")
    status = deploy.get("status") or {}
    ready = int(status.get("readyReplicas") or 0)
    desired = int(status.get("replicas") or status.get("updatedReplicas") or 0)
    if desired and ready < desired:
        reasons.append(f"server_rollout_incomplete:ready={ready}:desired={desired}")
    return {
        "ok": not reasons,
        "content": content,
        "volume_mounted": has_vol and has_mount,
        "server_ready_replicas": ready,
        "server_desired_replicas": desired,
        "worker_pin_label": HOSTNAME_LABEL,
        "reasons": reasons,
    }


def probe_opensandbox_auth(
    *,
    domain: str,
    api_key: str,
    protocol: str = "http",
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Verify OpenSandbox API key without creating a sandbox.

    Calls ``GET /v1/sandboxes`` with ``OPEN-SANDBOX-API-KEY``. Never echoes the
    key — only status / error class.
    """
    domain = str(domain or "").strip()
    key = str(api_key or "").strip()
    if not domain or not key:
        return {
            "ok": False,
            "error": "opensandbox_credentials_missing_or_empty",
            "http_status": None,
        }
    import urllib.error
    import urllib.request

    base = domain if "://" in domain else f"{protocol}://{domain}"
    url = base.rstrip("/") + "/v1/sandboxes?limit=1"
    req = urllib.request.Request(
        url,
        headers={"OPEN-SANDBOX-API-KEY": key, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            # Drain body; ignore contents (may list sandbox IDs only).
            resp.read(256)
            return {
                "ok": 200 <= status < 300,
                "http_status": status,
                "endpoint": "/v1/sandboxes",
            }
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "http_status": int(exc.code),
            "error": "http_error",
            "endpoint": "/v1/sandboxes",
            "detail": str(exc.reason)[:120],
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "http_status": None,
            "error": type(exc).__name__,
            "endpoint": "/v1/sandboxes",
            "detail": str(exc)[:120],
        }


def run_live_preflight(
    *,
    platforms: Sequence[str],
    required_bytes: int,
    preferred: str = "",
    apply_batch_template: bool = False,
    probe_auth: bool = False,
    kubectl: Sequence[str] = ("kubectl",),
    environ: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    env = environ or os.environ
    cred = evaluate_credential_preflight(platforms, environ=env)
    nodes = _kubectl_json(["get", "nodes"], kubectl=kubectl)
    pods = _kubectl_json(["get", "pods", "-A"], kubectl=kubectl)
    place = evaluate_placement_preflight(
        nodes,
        pods,
        preferred=preferred or str(env.get(ENV_WORKLOAD_NODE) or ""),
        required_bytes=required_bytes,
    )
    doc: dict[str, Any] = {
        "ok": bool(cred.get("ok") and place.get("ok")),
        "credentials": cred,
        "placement": place,
    }
    if apply_batch_template and place.get("worker"):
        try:
            doc["batch_template"] = apply_batchsandbox_template_overlay(
                str(place["worker"]),
                kubectl=kubectl,
            )
            if not doc["batch_template"].get("applied"):
                doc["ok"] = False
        except Exception as exc:  # noqa: BLE001
            doc["ok"] = False
            doc["batch_template"] = {
                "applied": False,
                "error": type(exc).__name__,
                "detail": str(exc)[:300],
            }
    if probe_auth and set(str(p).strip() for p in platforms) & OPENSANDBOX_PLATFORMS:
        auth = probe_opensandbox_auth(
            domain=str(env.get("OPEN_SANDBOX_DOMAIN") or ""),
            api_key=str(env.get("OPEN_SANDBOX_API_KEY") or ""),
        )
        doc["opensandbox_auth"] = auth
        if not auth.get("ok"):
            doc["ok"] = False
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platforms",
        default="native_pod substrate agent_sandbox opensandbox_batch",
        help="Space-separated platforms (for credential gating)",
    )
    parser.add_argument("--required-memory", default="4Gi")
    parser.add_argument("--margin-memory", default="512Mi")
    parser.add_argument("--workload-node", default="", help="Pin to this worker")
    parser.add_argument(
        "--apply-batch-template",
        action="store_true",
        help="Overlay OpenSandbox BatchSandbox template with worker nodeSelector",
    )
    parser.add_argument(
        "--probe-auth",
        action="store_true",
        help="Probe OpenSandbox API auth (GET /v1/sandboxes; never prints the key)",
    )
    parser.add_argument("--kubectl", action="store_true", help="Query live cluster")
    parser.add_argument(
        "--json-in",
        type=argparse.FileType("r"),
        help="Offline JSON with nodes+pods fixtures",
    )
    args = parser.parse_args(argv)
    platforms = str(args.platforms).split()
    required = parse_k8s_quantity_to_bytes(args.required_memory) + parse_k8s_quantity_to_bytes(
        args.margin_memory
    )

    if args.json_in:
        data = json.load(args.json_in)
        env = data.get("environ") or {}
        cred = evaluate_credential_preflight(platforms, environ=env)
        place = evaluate_placement_preflight(
            data.get("nodes") or {},
            data.get("pods") or {},
            preferred=args.workload_node or data.get("preferred") or "",
            required_bytes=required,
        )
        doc: dict[str, Any] = {
            "ok": bool(cred.get("ok") and place.get("ok")),
            "credentials": cred,
            "placement": place,
        }
        if args.apply_batch_template and place.get("worker"):
            doc["batch_template"] = apply_batchsandbox_template_overlay(
                str(place["worker"]),
                dry_run=True,
            )
            # Offline: also validate the generated template text.
            preview = evaluate_batch_template_text(
                batchsandbox_template_yaml(str(place["worker"])),
                str(place["worker"]),
            )
            doc["batch_template"]["verification"] = {
                "ok": preview.get("ok"),
                "content": preview,
                "dry_run": True,
            }
            if not preview.get("ok"):
                doc["ok"] = False
        if args.probe_auth:
            # Offline fixture may supply auth result without network I/O.
            if "opensandbox_auth" in data:
                doc["opensandbox_auth"] = data["opensandbox_auth"]
            else:
                doc["opensandbox_auth"] = probe_opensandbox_auth(
                    domain=str(env.get("OPEN_SANDBOX_DOMAIN") or ""),
                    api_key=str(env.get("OPEN_SANDBOX_API_KEY") or ""),
                )
            if not doc["opensandbox_auth"].get("ok"):
                doc["ok"] = False
        json.dump(doc, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0 if doc["ok"] else 2

    if not args.kubectl:
        parser.error("provide --kubectl or --json-in")

    # Resolve once so SCENARIO_A_WORKLOAD_NODE is echoed in the report.
    try:
        worker = resolve_workload_node(preferred=args.workload_node or None)
        os.environ.setdefault(ENV_WORKLOAD_NODE, worker)
    except Exception as exc:  # noqa: BLE001
        json.dump({"ok": False, "error": str(exc)}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 2

    doc = run_live_preflight(
        platforms=platforms,
        required_bytes=required,
        preferred=args.workload_node or worker,
        apply_batch_template=args.apply_batch_template,
        probe_auth=args.probe_auth,
    )
    json.dump(doc, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if doc.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
