#!/usr/bin/env python3
"""Firecracker e2e: create template (or reuse) -> create_from_template -> exec -> destroy."""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import timedelta
from pathlib import Path

from opensandbox.config import ConnectionConfig
from opensandbox.manager import SandboxManager
from opensandbox.models.templates import CreateTemplateRequest, TemplatePhase, TemplateReadiness
from opensandbox.sandbox import Sandbox


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--domain", default="localhost:8080")
    p.add_argument("--api-key", required=True)
    p.add_argument("--image", default="opensandbox/fsb-sandbox-golden:latest")
    p.add_argument("--publish", default="s3://sandbox-images/publish")
    p.add_argument("--template-id", default="", help="Reuse an existing Succeeded template")
    p.add_argument("--skip-create-template", action="store_true")
    args = p.parse_args()

    cfg = ConnectionConfig(
        domain=args.domain,
        protocol="http",
        api_key=args.api_key,
        use_server_proxy=True,
        request_timeout=timedelta(seconds=180),
    )

    tid = args.template_id.strip()
    if not args.skip_create_template and not tid:
        manager = await SandboxManager.create(cfg)
        print("creating template...", flush=True)
        created = await manager.create_template(
            CreateTemplateRequest(
                image=args.image,
                publish=args.publish,
                format="native",
                resource_limits={"cpu": "1", "memory": "512Mi", "disk": "2Gi"},
                readiness=TemplateReadiness(warmup_seconds=15),
                metadata={"origin": "deploy/opensandbox"},
            )
        )
        tid = created.template_id
        print(f"template_id={tid}", flush=True)
        for i in range(180):
            info = await manager.get_template(tid)
            phase = info.status.phase
            print(f"poll {i}: {phase}", flush=True)
            if phase == TemplatePhase.SUCCEEDED:
                break
            if phase == TemplatePhase.FAILED:
                raise SystemExit(f"template failed: {getattr(info.status, 'message', '')}")
            await asyncio.sleep(5)
        else:
            raise SystemExit("template build timed out")
        await manager.close()

    if not tid:
        raise SystemExit("--template-id required with --skip-create-template")

    print(f"creating sandbox from {tid}", flush=True)
    sandbox = await Sandbox.create_from_template(
        tid,
        timeout=timedelta(hours=1),
        ready_timeout=timedelta(seconds=600),
        connection_config=cfg,
        health_check_polling_interval=timedelta(milliseconds=200),
    )
    print(f"sandbox_id={sandbox.id}", flush=True)
    ex = await sandbox.commands.run(
        "echo hello-firecracker && uname -a && cat /etc/os-release | head -3"
    )
    texts = [x.text for x in (ex.logs.stdout or [])]
    print("STDOUT:", texts, flush=True)
    Path("/tmp/fsb-smoke-stdout.txt").write_text("\n".join(texts))
    await sandbox.destroy()
    print("destroyed OK", flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(130)
