#!/usr/bin/env python3
"""Merge Substrate certificate feature gates into a kubelet config.yaml.

ClusterTrustBundle / PodCertificate projected volumes require these gates on
the kubelet (apiserver alone is not enough). Uses PyYAML when available;
otherwise refuses rather than guessing about YAML layout.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REQUIRED_FEATURE_GATES = {
    "PodCertificateRequest": True,
    "ClusterTrustBundle": True,
    "ClusterTrustBundleProjection": True,
}


def render_config(content: str) -> str:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - environment guard
        raise SystemExit("PyYAML is required to edit kubelet config.yaml") from exc

    data = yaml.safe_load(content)
    if not isinstance(data, dict):
        raise ValueError("kubelet config must be a YAML mapping")
    if data.get("kind") not in (None, "KubeletConfiguration"):
        raise ValueError(f"unexpected kubelet kind: {data.get('kind')!r}")

    gates = data.get("featureGates")
    if gates is None:
        gates = {}
        data["featureGates"] = gates
    if not isinstance(gates, dict):
        raise ValueError("featureGates must be a mapping")

    gates.update(REQUIRED_FEATURE_GATES)
    # Prefer block style matching kubeadm output; keep key order stable-ish.
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        args.destination.write_text(render_config(args.source.read_text()))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
