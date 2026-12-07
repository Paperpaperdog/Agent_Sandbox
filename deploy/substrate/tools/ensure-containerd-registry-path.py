#!/usr/bin/env python3
"""Ensure containerd uses /etc/containerd/certs.d for registry hosts.toml."""

from __future__ import annotations

import sys
from pathlib import Path

CONFIG = Path("/etc/containerd/config.toml")
WANTED_DOUBLE = 'config_path = "/etc/containerd/certs.d"'
WANTED_SINGLE = "config_path = '/etc/containerd/certs.d'"


def main() -> int:
    text = CONFIG.read_text(encoding="utf-8")
    if WANTED_DOUBLE in text or WANTED_SINGLE in text:
        print("config_path already set")
        return 0

    v2_old = "[plugins.'io.containerd.cri.v1.images'.registry]\n      config_path = ''"
    v2_new = "[plugins.'io.containerd.cri.v1.images'.registry]\n      config_path = '/etc/containerd/certs.d'"
    v1_marker = '[plugins."io.containerd.grpc.v1.cri".registry]'

    if v2_old in text:
        CONFIG.write_text(text.replace(v2_old, v2_new, 1), encoding="utf-8")
        print("updated containerd v2 images.registry config_path")
        return 0

    if v1_marker in text:
        CONFIG.write_text(
            text.replace(
                v1_marker,
                v1_marker + '\n  config_path = "/etc/containerd/certs.d"',
                1,
            ),
            encoding="utf-8",
        )
        print("updated containerd v1 cri.registry config_path")
        return 0

    print("containerd registry section is missing or unsupported", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
