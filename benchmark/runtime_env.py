"""Load a local benchmark environment file without committing secrets."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Iterable, Mapping, MutableMapping, Optional, Sequence


# Credentials and local path hints only. Campaign orchestration controls must
# never be supplied by runtime.env (shell ``source`` historically overwrote
# GIT_SHA / APPROVE_REPEATS mid-matrix).
ALLOWED_KEYS = {
    "OPEN_SANDBOX_API_KEY",
    "OPEN_SANDBOX_DOMAIN",
    "OPENSANDBOX_FAST_TEMPLATE_ID",
    "KUBECONFIG",
    "PRESERVE_DIR",
    "SCENARIO_A_WORKLOAD_NODE",
}

# Rejected if present in runtime.env — even when empty.
FORBIDDEN_ORCHESTRATION_KEYS = {
    "GIT_SHA",
    "APPROVE_REPEATS",
    "VALIDATION_GATE_REPORT",
    "PLATFORMS",
    "MODES",
    "REPEATS",
    "PHASE",
    "STOP_ON_FAIL",
    "DRY_RUN",
    "REQUIRE_PRESERVE",
    "REQUIRE_TRACE",
    "STRATUM_HOST_CLASS",
    "OUT_ROOT",
    "CONFIG",
    "WORKLOAD_VARIANT",
}

OPENSANDBOX_PLATFORMS = frozenset({"opensandbox_batch", "opensandbox_fast"})
OPENSANDBOX_REQUIRED_KEYS = ("OPEN_SANDBOX_API_KEY", "OPEN_SANDBOX_DOMAIN")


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
        if key in FORBIDDEN_ORCHESTRATION_KEYS:
            raise ValueError(
                f"{env_path}:{line_no}: orchestration variable {key} must not "
                "appear in runtime.env (set it in the process environment / "
                "matrix script instead)"
            )
        if key not in ALLOWED_KEYS:
            raise ValueError(f"{env_path}:{line_no}: unsupported variable {key}")
        values[key] = _unquote(value)
    return values


def load_environment_file(
    path: Path | str,
    *,
    environ: Optional[MutableMapping[str, str]] = None,
) -> Dict[str, str]:
    """Load file values as fallbacks; existing process variables win."""
    target: MutableMapping[str, str] = environ if environ is not None else os.environ
    loaded = parse_environment_file(path)
    for key, value in loaded.items():
        if key not in target:
            target[key] = value
    return loaded


def missing_runtime_values(
    keys: Iterable[str],
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> list[str]:
    env = environ if environ is not None else os.environ
    return [key for key in keys if not str(env.get(key) or "").strip()]


def require_opensandbox_credentials(
    platforms: Sequence[str],
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> None:
    """Fail closed when OpenSandbox platforms are selected without credentials.

    Does not echo secret values — only reports which variable names are missing
    or empty.
    """
    selected = {str(p).strip() for p in platforms if str(p).strip()}
    if not (selected & OPENSANDBOX_PLATFORMS):
        return
    missing = missing_runtime_values(OPENSANDBOX_REQUIRED_KEYS, environ=environ)
    if missing:
        raise ValueError(
            "OpenSandbox credentials missing or empty before matrix start: "
            + ", ".join(missing)
        )


def shell_exports_for_missing(
    path: Path | str,
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Emit ``export KEY=...`` lines only for allowed keys not already set.

    Used by ``run_controlled_matrix.sh`` so ``source`` never clobbers
    orchestration controls already present in the process environment.
    """
    env = environ if environ is not None else os.environ
    loaded = parse_environment_file(path)
    lines: list[str] = []
    for key, value in loaded.items():
        if str(env.get(key) or "").strip():
            continue
        # bash single-quote escaping
        escaped = value.replace("'", "'\"'\"'")
        lines.append(f"export {key}='{escaped}'")
    return "\n".join(lines) + ("\n" if lines else "")
