#!/usr/bin/env python3
"""CLI entry for Scenario A offline/live runs."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import yaml

from benchmark.adapters.native_pod import NativePodAdapter
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.metrics.recorder import EventRecorder
from benchmark.scenarios.scenario_a import ScenarioAConfig, ScenarioADriver


REGEN_IMAGE = (
    "10.158.4.1:5000/scenario-a/sweperf-django-11099@"
    "sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985"
)
PINNED_IMAGE = (
    "us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@"
    "sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea"
)


def _load_config(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    return yaml.safe_load(path.read_text()) or {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("native_pod", "substrate"), required=True)
    parser.add_argument("--mode", choices=("reference", "idle"), default="reference")
    parser.add_argument("--run-dir", type=Path, default=None)
    parser.add_argument("--config", type=Path, default=None, help="YAML config (pinned or regen)")
    parser.add_argument("--image", default=None, help="Override workload image reference")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--idle-seconds", type=float, default=None)
    parser.add_argument(
        "--workload-variant",
        choices=("regen", "pinned"),
        default="regen",
        help="regen uses Path C local digest (default); pinned keeps canonical AR ref",
    )
    args = parser.parse_args()

    cfg = _load_config(args.config)
    workload = cfg.get("workload", {}) if isinstance(cfg, dict) else {}
    digest_label = str(
        cfg.get("provenance_label")
        or (
            "not_digest_verified_path_c_regen"
            if args.workload_variant == "regen"
            else "canonical_pinned_ar_digest"
        )
    )

    if args.workload_variant == "pinned":
        default_image = str(workload.get("image") or PINNED_IMAGE)
    else:
        default_image = str(workload.get("image") or REGEN_IMAGE)
    image = args.image or default_image

    if args.workload_variant == "regen" and image == PINNED_IMAGE:
        print(
            "REFUSING: regen variant cannot silently use the canonical pinned image ref",
            file=sys.stderr,
        )
        return 2
    if args.workload_variant == "pinned" and "261fcc3c65aa5a6c" in image:
        print(
            "REFUSING: pinned variant cannot silently use the regenerated local digest",
            file=sys.stderr,
        )
        return 2

    run_id = uuid.uuid4().hex[:12]
    run_dir = args.run_dir or Path("results") / f"scenario_a_{args.platform}_{args.mode}_{run_id}"

    adapter: Any
    if args.platform == "native_pod":
        adapter = NativePodAdapter(
            kubeconfig=args.kubeconfig,
            image=image,
            digest_label=digest_label,
            enable_readiness_probe=False,
        )
    else:
        adapter = SubstrateAdapter(
            kubeconfig=args.kubeconfig,
            image=image,
            digest_label=digest_label,
        )

    idle_seconds = args.idle_seconds
    if idle_seconds is None:
        idle_seconds = float(workload.get("idle_gap_seconds", 243.0))

    config = ScenarioAConfig(
        reference_mode=(args.mode == "reference"),
        idle_seconds=idle_seconds,
        digest_label=digest_label,
        run_id=run_id,
    )
    recorder = EventRecorder(run_dir)
    recorder.write_meta(
        platform=args.platform,
        mode=args.mode,
        image=image,
        workload_variant=args.workload_variant,
        digest_label=digest_label,
        run_id=run_id,
        canonical_pinned_image=PINNED_IMAGE,
        note="Regenerated-image success is not digest equivalence with the AR pin",
    )
    driver = ScenarioADriver(adapter, config, recorder=recorder)
    acquire_cfg: dict[str, Any] = {
        "image": image,
        "enable_readiness_probe": False,
    }
    try:
        events = driver.run(acquire_cfg)
    except Exception as exc:  # noqa: BLE001
        recorder.emit("run_error", error=str(exc), run_id=run_id)
        print(f"RUN FAILED: {exc}", file=sys.stderr)
        print(f"events: {recorder.path}", file=sys.stderr)
        return 1

    summary = {
        "run_id": run_id,
        "event_count": len(events),
        "counts": recorder.counts(),
        "run_dir": str(run_dir),
        "digest_label": digest_label,
        "image": image,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
