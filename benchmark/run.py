#!/usr/bin/env python3
"""CLI entry for Scenario A offline/live runs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from benchmark.adapters.native_pod import NativePodAdapter
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.metrics.recorder import EventRecorder
from benchmark.scenarios.scenario_a import ScenarioAConfig, ScenarioADriver


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("native_pod", "substrate"), required=True)
    parser.add_argument("--mode", choices=("reference", "idle"), default="reference")
    parser.add_argument("--run-dir", type=Path, default=Path("results/scenario_a_run"))
    parser.add_argument("--image", default=None, help="Override workload image reference")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--idle-seconds", type=float, default=243.0)
    args = parser.parse_args()

    adapter: Any
    if args.platform == "native_pod":
        adapter = NativePodAdapter(kubeconfig=args.kubeconfig)
    else:
        adapter = SubstrateAdapter()

    config = ScenarioAConfig(
        reference_mode=(args.mode == "reference"),
        idle_seconds=args.idle_seconds,
    )
    recorder = EventRecorder(args.run_dir)
    recorder.write_meta(
        platform=args.platform,
        mode=args.mode,
        image=args.image,
        note="Live success is not claimed by invoking this CLI alone",
    )
    driver = ScenarioADriver(adapter, config, recorder=recorder)
    acquire_cfg = {}
    if args.image:
        acquire_cfg["image"] = args.image
    try:
        events = driver.run(acquire_cfg)
    except Exception as exc:  # noqa: BLE001
        recorder.emit("run_error", error=str(exc))
        print(f"RUN FAILED: {exc}", file=sys.stderr)
        print(f"events: {recorder.path}", file=sys.stderr)
        return 1

    summary = {
        "event_count": len(events),
        "counts": recorder.counts(),
        "run_dir": str(args.run_dir),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
