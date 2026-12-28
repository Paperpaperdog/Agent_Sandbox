"""Platform adapter interface and shared timing/probe helpers."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Protocol, Tuple


Range = Tuple[int, int]

# Shared fast polling/backoff parameters across all four VM adapters so
# readiness/reclaim polling quantization affects every platform identically.
POLL_INITIAL_S: float = 0.1
POLL_MAX_S: float = 0.25
POLL_FACTOR: float = 1.5

_MEM_UNITS: Mapping[str, int] = {
    "": 1,
    "k": 1000,
    "m": 1000**2,
    "g": 1000**3,
    "t": 1000**4,
    "ki": 1024,
    "mi": 1024**2,
    "gi": 1024**3,
    "ti": 1024**4,
}


def next_backoff_s(
    current_s: float,
    *,
    max_s: float = POLL_MAX_S,
    factor: float = POLL_FACTOR,
) -> float:
    """Compute the next bounded polling interval."""
    if current_s <= 0:
        return min(POLL_INITIAL_S, max_s)
    return min(current_s * factor, max_s)


def sleep_backoff(
    sleeper: Callable[[float], None],
    current_s: float,
    remaining_s: Optional[float] = None,
    *,
    max_s: float = POLL_MAX_S,
    factor: float = POLL_FACTOR,
) -> float:
    """Sleep for ``min(current_s, remaining_s)`` and return the next backoff."""
    delay = min(max(0.0, current_s), max_s)
    if remaining_s is not None:
        delay = min(delay, max(0.0, remaining_s))
    if delay > 0:
        sleeper(delay)
    return next_backoff_s(current_s, max_s=max_s, factor=factor)


def mono_ns_from_clock(clock: Callable[[], float]) -> int:
    """Return monotonic nanoseconds using ``time.monotonic_ns`` for default clock."""
    if clock is time.monotonic:
        return time.monotonic_ns()
    return round(float(clock()) * 1_000_000_000)


def parse_cpu_millicores(cpu: str) -> int:
    """Parse Kubernetes CPU string (e.g. ``'2'``, ``'500m'``, ``'1.5'``) to millicores."""
    text = str(cpu).strip()
    if not text:
        raise ValueError("empty CPU specification")
    if text.endswith("m"):
        val = int(round(float(text[:-1])))
    else:
        val = int(round(float(text) * 1000.0))
    if val <= 0:
        raise ValueError(f"CPU must be positive, got {cpu!r}")
    return val


def parse_memory_bytes(memory: str) -> int:
    """Parse Kubernetes memory quantity (e.g. ``'4Gi'``, ``'512Mi'``) to bytes."""
    text = str(memory).strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)", text)
    if not match:
        raise ValueError(f"invalid memory quantity: {memory!r}")
    amount = float(match.group(1))
    unit = match.group(2).lower()
    if unit not in _MEM_UNITS:
        raise ValueError(f"unsupported memory unit in {memory!r}")
    out = int(round(amount * _MEM_UNITS[unit]))
    if out <= 0:
        raise ValueError(f"memory must be positive, got {memory!r}")
    return out


def build_probe_result(
    nonce: str,
    *,
    exit_code: int,
    stdout: str,
    stderr: str = "",
    transport: str = "",
    probe_exec_ms: Optional[float] = None,
) -> Dict[str, Any]:
    """Uniform client-verified First Verified Command (LC02) probe result."""
    ok = int(exit_code) == 0 and stdout == nonce
    out: Dict[str, Any] = {
        "ok": ok,
        "exit_code": int(exit_code),
        "stdout": stdout,
        "stderr": stderr[:500] if stderr else "",
        "nonce": nonce,
        "transport": transport,
        "mutated_trace_progress": False,
    }
    if probe_exec_ms is not None:
        out["probe_exec_ms"] = float(probe_exec_ms)
    return out


@dataclass
class LogicalHandle:
    platform: str
    identity: str
    meta: Dict[str, Any]


@dataclass
class JobHandle:
    job_id: str
    start_step: int
    end_step: int


class PlatformAdapter(Protocol):
    """Core adapter protocol; optional v2 hooks are checked dynamically.

    Optional lifecycle hooks implemented by VM adapters:
    - ``prepare(config) -> Dict[str, Any]`` (one-time setup/versions outside timers)
    - ``probe_first_command(handle, nonce) -> Dict[str, Any]`` (LC02 non-mutating probe)
    - ``pause_transport() -> None`` / ``ensure_transport(handle) -> Dict[str, Any]``
    - ``suspend_sandbox(handle) -> Dict[str, Any]`` / ``resume_sandbox(handle) -> Dict[str, Any]``
    - ``observe_lifecycle(handle) -> Dict[str, Any]``
    - ``sample_resources(handle) -> Dict[str, Any]``
    - ``release_with_reclaim(handle) -> Dict[str, Any]`` (emits distinct LC10 & LC11 timestamps)
    """

    name: str

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle: ...

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle: ...

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]: ...

    def health(self, handle: LogicalHandle) -> Dict[str, Any]: ...

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]: ...

    def release(self, handle: LogicalHandle) -> None: ...
