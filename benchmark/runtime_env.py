"""Load a local benchmark environment file without committing secrets."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Iterable, Optional


ALLOWED_KEYS = {
    "OPEN_SANDBOX_API_KEY",
    "OPEN_SANDBOX_DOMAIN",
    "OPENSANDBOX_FAST_TEMPLATE_ID",
    "KUBECONFIG",
    "GIT_SHA",
    "PRESERVE_DIR",
}


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def parse_environment_file(path: Path | str) -> Dict[str, str]:
    """Parse KEY=VALUE lines; comments and ``export KEY=...`` are accepted."""
    env_path = Path(path)
    if not env_path.exists():
        raise FileNotFoundError(f"runtime environment file not found: {env_path}")
    values: Dict[str, str] = {}
    for line_no, raw in enumerate(env_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"{env_path}:{line_no}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"{env_path}:{line_no}: empty variable name")
        if key not in ALLOWED_KEYS:
            raise ValueError(f"{env_path}:{line_no}: unsupported variable {key}")
        values[key] = _unquote(value)
    return values


def load_environment_file(
    path: Path | str,
    *,
    environ: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Load file values as fallbacks; existing process variables win."""
    target = environ if environ is not None else os.environ
    loaded = parse_environment_file(path)
    for key, value in loaded.items():
        if key not in target:
            target[key] = value
    return loaded


def missing_runtime_values(keys: Iterable[str]) -> list[str]:
    return [key for key in keys if not str(os.environ.get(key) or "").strip()]
