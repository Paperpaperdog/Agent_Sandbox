#!/usr/bin/env python3
"""Build and verify the exact Scenario A Fast Sandbox template."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmark.runtime_env import load_environment_file


def _model_dump(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path("benchmark/configs/runtime.env"),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("benchmark/configs/scenario_a_ghcr_status_api.yaml"),
    )
    parser.add_argument(
        "--publish",
        default="s3://sandbox-images/publish",
        help="Fast template publish destination",
    )
    parser.add_argument("--format", choices=("native", "overlaybd"), default="native")
    parser.add_argument("--timeout-s", type=float, default=1800.0)
    parser.add_argument("--poll-s", type=float, default=5.0)
    args = parser.parse_args()

    if args.env_file.exists():
        load_environment_file(args.env_file)
    api_key = os.environ.get("OPEN_SANDBOX_API_KEY")
    domain = os.environ.get("OPEN_SANDBOX_DOMAIN") or "localhost:8080"
    if not api_key:
        raise SystemExit(
            "OPEN_SANDBOX_API_KEY is required; copy runtime.env.example "
            "to runtime.env and fill it"
        )

    cfg = yaml.safe_load(args.config.read_text()) or {}
    workload = cfg.get("workload") or {}
    resources = cfg.get("resources") or {}
    image = str(workload.get("image") or "")
    command = list(workload.get("container_command") or [])
    cpu = str(resources.get("cpu") or "2")
    memory = str(resources.get("memory") or "4Gi")
    disk = str(resources.get("disk") or "2Gi")
    if not image or not command:
        raise SystemExit("config must contain workload.image and container_command")

    try:
        from opensandbox.config.connection_sync import ConnectionConfigSync
        from opensandbox.models.templates import (
            CreateTemplateRequest,
            TemplatePhase,
            TemplateReadiness,
        )
        from opensandbox.sync.manager import SandboxManagerSync
    except ImportError as exc:
        raise SystemExit(
            "OpenSandbox SDK unavailable; install benchmark/requirements.txt"
        ) from exc

    config = ConnectionConfigSync(
        domain=domain,
        api_key=api_key,
        protocol="http",
        request_timeout=timedelta(seconds=60),
        use_server_proxy=False,
    )
    manager = SandboxManagerSync.create(config)
    try:
        request = CreateTemplateRequest(
            image=image,
            publish=args.publish,
            format=args.format,
            resource_limits={"cpu": cpu, "memory": memory, "disk": disk},
            entrypoint=command,
            env={"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
            metadata={
                "scenario": "scenario-a",
                "provenance": str(cfg.get("provenance_label") or "")[:63],
                "trace_sha256": str(workload.get("trace_sha256") or "")[:32],
            },
            readiness=TemplateReadiness(warmup_seconds=15),
        )
        created = manager.create_template(request)
        created_data = _model_dump(created)
        template_id = str(
            created_data.get("template_id")
            or created_data.get("templateId")
            or ""
        )
        if not template_id:
            raise RuntimeError("template create returned no template_id")

        deadline = time.monotonic() + args.timeout_s
        last = created_data
        while time.monotonic() < deadline:
            info = manager.get_template(template_id)
            last = _model_dump(info)
            status = last.get("status") or {}
            phase = str(status.get("phase") or "")
            if phase == TemplatePhase.SUCCEEDED:
                result = {
                    "template_id": template_id,
                    "image": image,
                    "entrypoint": command,
                    "env": {"SWEPERF_DISABLE_INTERNAL_SLEEP": "1"},
                    "resource_limits": {
                        "cpu": cpu,
                        "memory": memory,
                        "disk": disk,
                    },
                    "phase": phase,
                    "manifest_ref": status.get("manifestRef"),
                    "config": str(args.config),
                    "publish": args.publish,
                }
                print(json.dumps(result, indent=2))
                return 0
            if phase == TemplatePhase.FAILED:
                raise RuntimeError(
                    f"template build failed: {status.get('message') or last}"
                )
            time.sleep(args.poll_s)
        raise TimeoutError(
            f"template {template_id} did not succeed within {args.timeout_s}s; "
            f"last={last}"
        )
    finally:
        manager.close()


if __name__ == "__main__":
    raise SystemExit(main())
