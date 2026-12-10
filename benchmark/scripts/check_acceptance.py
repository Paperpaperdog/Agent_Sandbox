#!/usr/bin/env python3
"""CLI wrapper around Scenario A event-evidence acceptance checking."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from benchmark.validation.acceptance import evaluate_run_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--mode", default=None)
    parser.add_argument("--exit-code", type=int, default=None)
    parser.add_argument("--no-require-trace", action="store_true")
    parser.add_argument("--idle-seconds", type=float, default=243.0)
    args = parser.parse_args()
    result = evaluate_run_dir(
        args.run_dir,
        mode=args.mode,
        exit_code=args.exit_code,
        require_trace_verify=not args.no_require_trace,
        idle_seconds=args.idle_seconds,
    )
    print(json.dumps(result.to_dict(), indent=2))
    if result.verdict == "PASS":
        return 0
    if result.verdict == "BLOCKED":
        return 12
    return 11


if __name__ == "__main__":
    raise SystemExit(main())
