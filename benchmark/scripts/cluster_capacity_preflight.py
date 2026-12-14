#!/usr/bin/env python3
"""CLI entrypoint for cluster capacity preflight."""

from __future__ import annotations

from benchmark.validation.capacity_preflight import main

if __name__ == "__main__":
    raise SystemExit(main())
