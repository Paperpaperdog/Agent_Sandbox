#!/usr/bin/env python3
"""Analyze an extracted SWE-perf trace.json into a step inventory.

Does not invent commands. Exits non-zero if trace.json is missing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


CYCLE_RANGES = (
    (1, 1, 4),
    (2, 5, 8),
    (3, 9, 12),
    (4, 13, 15),
)


def cycle_for_step(step: int) -> int:
    for cycle, start, end in CYCLE_RANGES:
        if start <= step <= end:
            return cycle
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace",
        type=Path,
        default=Path(__file__).with_name("trace.json"),
        help="Path to extracted immutable trace.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).with_name("step_inventory.json"),
        help="Machine-readable inventory output",
    )
    parser.add_argument(
        "--markdown",
        type=Path,
        default=Path(__file__).with_name("step_inventory.md"),
        help="Human-readable inventory markdown",
    )
    args = parser.parse_args()

    if not args.trace.is_file():
        print(
            f"BLOCKER: missing {args.trace}. Run inspect_artifact.sh on a "
            "Docker-capable host with Artifact Registry access first.",
            file=sys.stderr,
        )
        return 2

    data = json.loads(args.trace.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        print(f"trace.json is not a JSON list: {type(data)}", file=sys.stderr)
        return 3

    rows = []
    for idx, item in enumerate(data, start=1):
        if isinstance(item, dict):
            command = item.get("command", "")
            sleep = item.get("sleep")
            extra = {k: v for k, v in item.items() if k not in {"command", "sleep"}}
        else:
            command = str(item)
            sleep = None
            extra = {}
        rows.append(
            {
                "step": idx,
                "cycle": cycle_for_step(idx),
                "command": command,
                "sleep": sleep,
                "extra_fields": extra,
                "candidate_assertion": "TBD after reference run (T4); do not invent",
                "notes": "",
            }
        )

    inventory = {
        "trace": str(args.trace.resolve()),
        "entry_count": len(rows),
        "expected_steps": 15,
        "matches_expected": len(rows) == 15,
        "cycle_ranges": [
            {"cycle": c, "start_step": s, "end_step": e} for c, s, e in CYCLE_RANGES
        ],
        "steps": rows,
    }
    args.out.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# SWE-perf django-11099 step inventory",
        "",
        f"- Trace: `{args.trace}`",
        f"- Entries: **{len(rows)}** (expected 15)",
        "",
        "| step | cycle | command/reference | sleep | candidate assertion | notes |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        cmd = row["command"].replace("|", "\\|").replace("\n", "\\n")
        if len(cmd) > 120:
            cmd = cmd[:117] + "..."
        lines.append(
            f"| {row['step']} | {row['cycle']} | `{cmd}` | {row['sleep']} | {row['candidate_assertion']} | |"
        )
    lines.append("")
    args.markdown.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
