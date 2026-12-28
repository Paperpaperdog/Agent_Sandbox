#!/usr/bin/env python3
"""Extract compact Scenario A cell metrics from events.jsonl (+ optional acceptance).

Validation-only helper. Does not treat sessions as formal repeats.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _load_events(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            events.append(json.loads(line))
    return events


def _payload(evt: dict[str, Any]) -> dict[str, Any]:
    p = evt.get("payload")
    return p if isinstance(p, dict) else {}


def _durations(events: list[dict[str, Any]], name: str) -> list[float]:
    out: list[float] = []
    for evt in events:
        if evt.get("name") != name:
            continue
        p = _payload(evt)
        val = p.get("duration_s")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out.append(float(val))
    return out


def extract_cell_metrics(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a compact metrics dict for one cell's events stream."""
    acquire = _durations(events, "acquire_end")
    first_exec = _durations(events, "common_first_exec_latency")
    cleanup = _durations(events, "cleanup_end")
    replay = _durations(events, "replay_cycle_1_end")
    # Prefer numbered cycle end events when present
    replay_cycles = []
    verify_cycles = []
    for i in range(1, 8):
        rd = _durations(events, f"replay_cycle_{i}_end")
        vd = _durations(events, f"verify_cycle_{i}_end")
        if rd:
            replay_cycles.append(rd[0])
        if vd:
            verify_cycles.append(vd[0])
    if not replay_cycles and replay:
        replay_cycles = replay

    post_idle_ckpt = _durations(events, "post_idle_checkpoint_verification_latency")
    post_idle_transport = _durations(events, "post_idle_transport")
    transport_paused = sum(1 for e in events if e.get("name") == "transport_paused")

    idle_cpu: list[float] = []
    idle_mem: list[float] = []
    coverage: list[dict[str, Any]] = []
    sample_counts: list[int] = []
    sources: set[str] = set()
    for evt in events:
        if evt.get("name") != "idle_end":
            continue
        p = _payload(evt)
        ri = p.get("resource_integrals") or {}
        integrals_valid = ri.get("integrals_valid")
        if integrals_valid is not False:
            cpu_val = ri.get("cpu_seconds")
            if isinstance(cpu_val, (int, float)) and not isinstance(cpu_val, bool):
                idle_cpu.append(float(cpu_val))
            mem_val = ri.get("memory_gib_seconds")
            if isinstance(mem_val, (int, float)) and not isinstance(mem_val, bool):
                idle_mem.append(float(mem_val))
        cov = p.get("measurement_coverage") or ri.get("measurement_coverage") or {}
        if isinstance(cov, dict):
            coverage.append(
                {
                    "cpu_coverage_ratio": cov.get("cpu_coverage_ratio"),
                    "memory_coverage_ratio": cov.get("memory_coverage_ratio"),
                    "sample_count": ri.get("sample_count"),
                    "integrals_valid": integrals_valid,
                }
            )
            if ri.get("sample_count") is not None:
                sample_counts.append(int(ri["sample_count"]))
        for raw in p.get("raw_resource_samples") or []:
            if isinstance(raw, dict) and raw.get("source"):
                sources.add(str(raw["source"]))

    for evt in events:
        if evt.get("name") != "resource_sample":
            continue
        sample = _payload(evt).get("sample") or {}
        if sample.get("source"):
            sources.add(str(sample["source"]))

    lifecycle_phases: set[str] = set()
    ready_true = 0
    ready_false = 0
    for evt in events:
        if evt.get("name") != "lifecycle_observe":
            continue
        snap = _payload(evt).get("snapshot") or {}
        phase = snap.get("phase")
        if phase:
            lifecycle_phases.add(str(phase))
        for cond in snap.get("sandbox_conditions") or []:
            if not isinstance(cond, dict):
                continue
            if cond.get("type") == "Ready":
                if str(cond.get("status")) == "True":
                    ready_true += 1
                else:
                    ready_false += 1
        # Batch may encode status differently
        st = snap.get("status") or snap.get("sandbox_status")
        if isinstance(st, str):
            lifecycle_phases.add(st)

    reclaim: dict[str, Any] | None = None
    identity: str | None = None
    for evt in events:
        if evt.get("name") != "release":
            continue
        p = _payload(evt)
        identity = p.get("identity")
        reclaim = p.get("reclaim") if isinstance(p.get("reclaim"), dict) else None

    acquire_ok = None
    acquire_error = None
    for evt in events:
        if evt.get("name") != "acquire_end":
            continue
        p = _payload(evt)
        acquire_ok = p.get("ok")
        acquire_error = p.get("error")

    return {
        "acquire_latency_s": acquire[0] if acquire else None,
        "acquire_ok": acquire_ok,
        "acquire_error": acquire_error,
        "first_exec_latency_s": first_exec[0] if first_exec else None,
        "cleanup_latency_s": cleanup[0] if cleanup else None,
        "replay_cycle_durations_s": replay_cycles,
        "verify_cycle_durations_s": verify_cycles,
        "post_idle_checkpoint_verification_latency_s": post_idle_ckpt,
        "post_idle_transport_latency_s": post_idle_transport,
        "transport_paused_count": transport_paused,
        "idle_cpu_integral_s": idle_cpu,
        "idle_memory_gib_s": idle_mem,
        "idle_measurement_coverage": coverage,
        "idle_sample_counts": sample_counts,
        "resource_sources": sorted(sources),
        "lifecycle_phases": sorted(lifecycle_phases),
        "lifecycle_ready_true_observations": ready_true,
        "lifecycle_ready_false_observations": ready_false,
        "identity": identity,
        "reclaim": reclaim,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "events",
        type=Path,
        nargs="*",
        help="events.jsonl path(s) (labels default to paths)",
    )
    parser.add_argument(
        "--cell",
        action="append",
        default=[],
        metavar="LABEL=PATH",
        help="Labeled cell (repeatable). Prefer this over interleaved --label.",
    )
    parser.add_argument(
        "--label",
        action="append",
        default=[],
        help="Optional labels aligned with positional events paths",
    )
    parser.add_argument("-o", "--output", type=Path, help="Write JSON document here")
    args = parser.parse_args(argv)

    pairs: list[tuple[str, Path]] = []
    for item in args.cell:
        if "=" not in item:
            parser.error(f"--cell requires LABEL=PATH, got {item!r}")
        label, raw = item.split("=", 1)
        pairs.append((label, Path(raw)))
    labels = list(args.label)
    while len(labels) < len(args.events):
        labels.append(str(args.events[len(labels)]))
    pairs.extend(zip(labels, args.events))
    if not pairs:
        parser.error("provide --cell LABEL=PATH and/or positional events paths")

    doc = {
        "schema": "scenario_a_cell_metrics_v1",
        "classification": "validation_extract_not_formal_repeats",
        "cells": {},
    }
    for label, path in pairs:
        events = _load_events(path)
        doc["cells"][label] = {
            "events_path": str(path),
            "event_count": len(events),
            "metrics": extract_cell_metrics(events),
        }

    text = json.dumps(doc, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
