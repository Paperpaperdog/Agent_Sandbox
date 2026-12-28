#!/usr/bin/env python3
"""CLI entry for Scenario A offline/live runs."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import uuid
from pathlib import Path
from typing import Any

import yaml

from benchmark.adapters.agent_sandbox import AgentSandboxAdapter
from benchmark.adapters.native_pod import NativePodAdapter
from benchmark.adapters.opensandbox_batch import OpenSandboxBatchAdapter
from benchmark.adapters.opensandbox_fast import OpenSandboxFastAdapter
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.adapters.workload_launch import (
    GHCR_STATUS_API_IMAGE,
    GHCR_STATUS_API_PROVENANCE,
    GHCR_STATUS_API_TRACE_SHA256,
    HISTORICAL_REPLAY_COMMAND,
    STATUS_API_SHIM_COMMAND,
    is_historical_campaign_image,
    resolve_container_command,
)
from benchmark.metrics.recorder import DEFAULT_CLOCK_DOMAIN, EventRecorder
from benchmark.runtime_env import load_environment_file
from benchmark.scenarios.scenario_a import (
    CONTRACT_VERSION,
    EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
    EXPERIMENT_NATIVE_IDLE,
    EXPERIMENT_ZERO_GAP_CONTROL,
    ScenarioAConfig,
    ScenarioADriver,
)


REGEN_IMAGE = (
    "10.158.4.1:5000/scenario-a/sweperf-django-11099@"
    "sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"
)
GHCR_CLEAN_IMAGE = (
    "ghcr.io/natynaro/sweperf-django-11099@"
    "sha256:bafee0a0e0373932956891150eb7fee4ec5cf576a27fb6a55553e7e464f96ed0"
)
PINNED_IMAGE = (
    "us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@"
    "sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea"
)

KNOWN_PLATFORMS = (
    "native_pod",
    "substrate",
    "agent_sandbox",
    "opensandbox_batch",
    "opensandbox_fast",
)


def _load_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    return yaml.safe_load(path.read_text()) or {}


def _unique_run_dir(base: Path) -> Path:
    """Refuse silent overwrite; preserve failed/prior attempts."""
    if not base.exists():
        return base
    if not any(base.iterdir()):
        return base
    for i in range(1, 1000):
        candidate = base.parent / f"{base.name}__attempt{i}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"could not allocate unique run dir near {base}")


def _build_adapter(
    platform_name: str,
    cfg: dict[str, Any],
    *,
    kubeconfig: str | None,
    image: str,
    digest_label: str,
    experiment_kind: str,
) -> Any:
    """Instantiate the selected platform adapter honoring YAML platform blocks."""
    platforms_cfg = cfg.get("platform") if isinstance(cfg, dict) else {}
    if not isinstance(platforms_cfg, dict):
        platforms_cfg = {}

    if platform_name == "native_pod":
        platform_cfg = dict(platforms_cfg.get("native_pod") or {})
        if kubeconfig:
            platform_cfg["kubeconfig"] = kubeconfig
        platform_cfg["image"] = image
        platform_cfg["digest_label"] = digest_label
        platform_cfg.setdefault("enable_readiness_probe", False)
        return NativePodAdapter(**platform_cfg)
    if platform_name == "substrate":
        platform_cfg = dict(platforms_cfg.get("substrate") or {})
        if kubeconfig:
            platform_cfg["kubeconfig"] = kubeconfig
        platform_cfg["image"] = image
        platform_cfg["digest_label"] = digest_label
        platform_cfg["allow_auto_resume_sandbox"] = (
            experiment_kind == EXPERIMENT_EXPLICIT_SUSPEND_RESUME
        )
        return SubstrateAdapter(**platform_cfg)
    if platform_name == "agent_sandbox":
        platform_cfg = dict(platforms_cfg.get("agent_sandbox") or {})
        if kubeconfig:
            platform_cfg["kubeconfig"] = kubeconfig
        platform_cfg.pop("image", None)
        return AgentSandboxAdapter(**platform_cfg)
    if platform_name == "opensandbox_batch":
        platform_cfg = dict(platforms_cfg.get("opensandbox_batch") or {})
        if kubeconfig:
            platform_cfg["kubeconfig"] = kubeconfig
        platform_cfg.pop("image", None)
        return OpenSandboxBatchAdapter(**platform_cfg)
    platform_cfg = dict(platforms_cfg.get("opensandbox_fast") or {})
    if kubeconfig:
        platform_cfg["kubeconfig"] = kubeconfig
    platform_cfg.pop("image", None)
    return OpenSandboxFastAdapter(**platform_cfg)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platform",
        choices=KNOWN_PLATFORMS,
        required=True,
    )
    parser.add_argument(
        "--mode",
        choices=("reference", "zero_gap", "idle", "explicit_suspend_resume"),
        default="reference",
        help="reference=no idle/return; zero_gap=A0 matched control (0s wait); "
        "idle=A1 native-policy 243s gaps; "
        "explicit_suspend_resume=A2 mechanism experiment (Substrate)",
    )
    parser.add_argument("--run-dir", type=Path, default=None)
    parser.add_argument("--config", type=Path, default=None, help="YAML config (pinned or regen)")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Local KEY=VALUE runtime file (secrets and live IDs; never commit)",
    )
    parser.add_argument("--image", default=None, help="Override workload image reference")
    parser.add_argument(
        "--require-replay-exit-status",
        action="store_true",
        help="Require terminal replay status to include exit_code=0 and the expected completed_step",
    )
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--idle-seconds", type=float, default=None)
    parser.add_argument(
        "--workload-variant",
        choices=("regen", "pinned", "ghcr_status_api"),
        default=None,
        help="regen=Path C local; pinned=canonical AR; ghcr_status_api=strict GHCR campaign",
    )
    parser.add_argument(
        "--lifecycle-poll-interval",
        type=float,
        default=5.0,
        help="Passive lifecycle/resource poll interval during idle (seconds)",
    )
    parser.add_argument(
        "--no-in-sandbox-django",
        action="store_true",
        help="Skip in-sandbox Django ASCIIUsernameValidator checks",
    )
    args = parser.parse_args()

    if args.env_file is not None:
        load_environment_file(args.env_file)

    if args.mode == "explicit_suspend_resume" and args.platform != "substrate":
        print("REFUSING: explicit_suspend_resume is Substrate-only", file=sys.stderr)
        return 2

    cfg = _load_config(args.config)
    workload = cfg.get("workload", {}) if isinstance(cfg, dict) else {}
    resources_cfg = cfg.get("resources", {}) if isinstance(cfg, dict) else {}

    # Infer campaign variant from config when not explicitly set.
    workload_variant = args.workload_variant
    if workload_variant is None:
        provenance = str(cfg.get("provenance_label") or "")
        if provenance == GHCR_STATUS_API_PROVENANCE or "status_api" in provenance:
            workload_variant = "ghcr_status_api"
        else:
            workload_variant = "regen"

    digest_label = str(
        cfg.get("provenance_label")
        or (
            GHCR_STATUS_API_PROVENANCE
            if workload_variant == "ghcr_status_api"
            else (
                "not_digest_verified_path_c_regen"
                if workload_variant == "regen"
                else "canonical_pinned_ar_digest"
            )
        )
    )

    if workload_variant == "pinned":
        default_image = str(workload.get("image") or PINNED_IMAGE)
    elif workload_variant == "ghcr_status_api":
        default_image = str(workload.get("image") or GHCR_STATUS_API_IMAGE)
    else:
        default_image = str(workload.get("image") or REGEN_IMAGE)
    image = args.image or default_image
    require_replay_exit_status = (
        args.require_replay_exit_status
        or bool(workload.get("require_replay_exit_status", False))
        or workload_variant == "ghcr_status_api"
    )
    if require_replay_exit_status and "@sha256:" not in image:
        print(
            "REFUSING: strict replay-status checking requires a digest-pinned image",
            file=sys.stderr,
        )
        return 2
    if require_replay_exit_status and not workload.get("trace_sha256"):
        print(
            "REFUSING: strict replay-status checking requires workload.trace_sha256",
            file=sys.stderr,
        )
        return 2
    if require_replay_exit_status and image == GHCR_CLEAN_IMAGE:
        print(
            "REFUSING: the cleaned-trace base image omits per-job exit_code and "
            "completed_step; use the status-API derivative digest",
            file=sys.stderr,
        )
        return 2

    if workload_variant == "regen" and image == PINNED_IMAGE:
        print(
            "REFUSING: regen variant cannot silently use the canonical pinned image ref",
            file=sys.stderr,
        )
        return 2
    if workload_variant == "pinned" and "261fcc3c65aa5a6c" in image:
        print(
            "REFUSING: pinned variant cannot silently use the regenerated local digest",
            file=sys.stderr,
        )
        return 2
    if workload_variant == "ghcr_status_api":
        if is_historical_campaign_image(image):
            print(
                "REFUSING: ghcr_status_api campaign must not use historical "
                "261fcc3… / bafee0… images",
                file=sys.stderr,
            )
            return 2
        if digest_label in {
            "canonical_pinned_ar_digest",
            "not_digest_verified_path_c_regen",
            "not_digest_verified_path_c_regen_from_public_traj",
        }:
            print(
                "REFUSING: misleading provenance label for GHCR status-API campaign",
                file=sys.stderr,
            )
            return 2
        expected_trace = str(workload.get("trace_sha256") or "")
        if expected_trace and expected_trace != GHCR_STATUS_API_TRACE_SHA256:
            print(
                "REFUSING: ghcr_status_api campaign requires pinned trace "
                f"{GHCR_STATUS_API_TRACE_SHA256}",
                file=sys.stderr,
            )
            return 2

    run_id = uuid.uuid4().hex[:12]
    requested = args.run_dir or Path("results") / f"scenario_a_{args.platform}_{args.mode}_{run_id}"
    run_dir = _unique_run_dir(requested)
    if run_dir != requested:
        print(f"NOTE: refusing overwrite of {requested}; using {run_dir}", file=sys.stderr)

    if args.mode == "explicit_suspend_resume":
        experiment_kind = EXPERIMENT_EXPLICIT_SUSPEND_RESUME
    elif args.mode == "zero_gap":
        experiment_kind = EXPERIMENT_ZERO_GAP_CONTROL
    else:
        experiment_kind = EXPERIMENT_NATIVE_IDLE
    reference_mode = args.mode == "reference"

    adapter = _build_adapter(
        args.platform,
        cfg,
        kubeconfig=args.kubeconfig,
        image=image,
        digest_label=digest_label,
        experiment_kind=experiment_kind,
    )

    if args.mode == "zero_gap":
        idle_seconds = 0.0
    elif args.idle_seconds is not None:
        idle_seconds = args.idle_seconds
    else:
        idle_seconds = float(workload.get("idle_gap_seconds", 243.0))

    config = ScenarioAConfig(
        reference_mode=reference_mode,
        idle_seconds=idle_seconds,
        experiment_kind=experiment_kind,
        digest_label=digest_label,
        run_id=run_id,
        lifecycle_poll_interval_s=args.lifecycle_poll_interval,
        resource_sample_interval_s=args.lifecycle_poll_interval,
        in_sandbox_django_checks=not args.no_in_sandbox_django,
        require_replay_exit_status=require_replay_exit_status,
    )
    launch_cfg = {
        "image": image,
        "digest_label": digest_label,
        "provenance_label": digest_label,
        "container_command": workload.get("container_command"),
        "use_status_api_shim": workload.get("use_status_api_shim"),
    }
    # Drop None so resolve falls through to digest/provenance inference.
    launch_cfg = {k: v for k, v in launch_cfg.items() if v is not None}
    effective_command = resolve_container_command(launch_cfg)

    trace_sha256_configured = bool(str(workload.get("trace_sha256") or "").strip())
    recorder = EventRecorder(
        run_dir,
        contract_version=CONTRACT_VERSION,
        logical_session_id=run_id,
        clock_domain=DEFAULT_CLOCK_DOMAIN,
    )
    recorder.write_meta(
        contract_version=CONTRACT_VERSION,
        platform=args.platform,
        mode=args.mode,
        experiment_kind=experiment_kind,
        image=image,
        workload_variant=workload_variant,
        digest_label=digest_label,
        run_id=run_id,
        canonical_pinned_image=PINNED_IMAGE,
        observe_native_idle_policy=bool(workload.get("observe_native_idle_policy", True)),
        require_replay_exit_status=config.require_replay_exit_status,
        configured_trace_sha256=workload.get("trace_sha256"),
        expected_trace_sha256_runtime_verified=trace_sha256_configured,
        effective_container_command=effective_command,
        historical_default_command=HISTORICAL_REPLAY_COMMAND,
        status_api_shim_command=STATUS_API_SHIM_COMMAND,
        resources_requested=resources_cfg,
        kubeconfig=args.kubeconfig,
        python_executable=sys.executable,
        python_version=platform.python_version(),
        note=(
            "Regenerated/GHCR status-API success is not digest equivalence with the AR pin"
        ),
    )
    driver = ScenarioADriver(adapter, config, recorder=recorder)
    acquire_cfg: dict[str, Any] = {
        "image": image,
        "digest_label": digest_label,
        "enable_readiness_probe": False,
        "resources": resources_cfg or {},
        "trace_sha256": workload.get("trace_sha256"),
    }
    if "container_command" in workload:
        acquire_cfg["container_command"] = workload.get("container_command")
    if "use_status_api_shim" in workload:
        acquire_cfg["use_status_api_shim"] = workload.get("use_status_api_shim")
    # Propagate nested resources to top-level for adapters that historically
    # only read cpu/memory keys.
    if isinstance(resources_cfg, dict):
        if "cpu" in resources_cfg:
            acquire_cfg["cpu"] = resources_cfg["cpu"]
        if "memory" in resources_cfg:
            acquire_cfg["memory"] = resources_cfg["memory"]

    try:
        events = driver.run(acquire_cfg)
    except Exception as exc:  # noqa: BLE001
        recorder.emit("run_error", error=str(exc), run_id=run_id)
        print(f"RUN FAILED: {exc}", file=sys.stderr)
        print(f"events preserved under: {run_dir}", file=sys.stderr)
        return 1

    summary = {
        "run_id": run_id,
        "event_count": len(events),
        "counts": recorder.counts(),
        "run_dir": str(run_dir),
        "digest_label": digest_label,
        "image": image,
        "mode": args.mode,
        "experiment_kind": experiment_kind,
        "effective_container_command": effective_command,
        "resources_requested": resources_cfg,
        "workload_variant": workload_variant,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
