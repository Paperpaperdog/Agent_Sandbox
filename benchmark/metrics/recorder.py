"""Structured event recorder for benchmark runs (v1 compatible + v2 fields).

Supports single-capture monotonic timestamps (`t_mono_ns` / `t_mono`) so callers
capture a boundary timestamp once and persist it unchanged, plus optional
Measurement Contract v2 correlation fields (`contract_version`,
`logical_session_id`, `operation_id`, `parent_operation_id`, `attempt_id`,
`clock_domain`).
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


DEFAULT_CLOCK_DOMAIN = "driver_monotonic"
_NS_PER_SECOND = 1_000_000_000
_MAX_FLOAT_NS_DRIFT = 1_000  # 1 microsecond tolerance when both t_mono & t_mono_ns are passed


def capture_mono(
    clock: Optional[Callable[[], float]] = None,
    clock_ns: Optional[Callable[[], int]] = None,
) -> Tuple[float, int]:
    """Capture a single monotonic reading as ``(t_mono_seconds, t_mono_ns)``."""
    if clock_ns is not None:
        ns = _validate_t_mono_ns(clock_ns())
        return ns / _NS_PER_SECOND, ns
    if clock is not None:
        sec = _validate_t_mono(clock())
        return sec, round(sec * _NS_PER_SECOND)
    ns = time.monotonic_ns()
    return ns / _NS_PER_SECOND, ns


def duration_ms(
    start_ns: int,
    end_ns: int,
    *,
    start_clock_domain: Optional[str] = None,
    end_clock_domain: Optional[str] = None,
) -> float:
    """Compute ``(end_ns - start_ns) / 1e6`` ms, rejecting reversed or mismatched clocks."""
    s = _validate_t_mono_ns(start_ns)
    e = _validate_t_mono_ns(end_ns)
    if (
        start_clock_domain is not None
        and end_clock_domain is not None
        and start_clock_domain != end_clock_domain
    ):
        raise ValueError(
            f"incompatible clock domains: {start_clock_domain!r} vs {end_clock_domain!r}"
        )
    if e < s:
        raise ValueError(f"reversed monotonic timestamps: end_ns={e} < start_ns={s}")
    return (e - s) / 1_000_000.0


def duration_s(
    start_ns: int,
    end_ns: int,
    *,
    start_clock_domain: Optional[str] = None,
    end_clock_domain: Optional[str] = None,
) -> float:
    """Compute ``(end_ns - start_ns) / 1e9`` s, rejecting reversed or mismatched clocks."""
    return (
        duration_ms(
            start_ns,
            end_ns,
            start_clock_domain=start_clock_domain,
            end_clock_domain=end_clock_domain,
        )
        / 1_000.0
    )


def _validate_t_mono(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"t_mono must be a finite non-negative number, got {value!r}")
    sec = float(value)
    if not math.isfinite(sec) or sec < 0.0:
        raise ValueError(f"t_mono must be finite and >= 0, got {value!r}")
    return sec


def _validate_t_mono_ns(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"t_mono_ns must be a non-negative int, got {value!r}")
    if value < 0:
        raise ValueError(f"t_mono_ns must be >= 0, got {value!r}")
    return value


@dataclass
class RecordedEvent:
    seq: int
    name: str
    t_mono: float
    t_wall_utc: str
    payload: Dict[str, Any] = field(default_factory=dict)
    t_mono_ns: Optional[int] = None
    contract_version: Optional[str] = None
    logical_session_id: Optional[str] = None
    operation_id: Optional[str] = None
    parent_operation_id: Optional[str] = None
    attempt_id: Optional[str] = None
    clock_domain: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize preserving v1 keys and adding populated v2 fields."""
        out: Dict[str, Any] = {
            "seq": self.seq,
            "name": self.name,
            "t_mono": self.t_mono,
            "t_wall_utc": self.t_wall_utc,
            "payload": self.payload,
        }
        if self.t_mono_ns is not None:
            out["t_mono_ns"] = self.t_mono_ns
        for key in (
            "contract_version",
            "logical_session_id",
            "operation_id",
            "parent_operation_id",
            "attempt_id",
            "clock_domain",
        ):
            val = getattr(self, key)
            if val is not None:
                out[key] = val
        return out


class EventRecorder:
    """Append-only JSONL recorder with an in-memory index."""

    def __init__(
        self,
        run_dir: Path,
        clock: Optional[Callable[[], float]] = None,
        *,
        clock_ns: Optional[Callable[[], int]] = None,
        contract_version: Optional[str] = None,
        logical_session_id: Optional[str] = None,
        clock_domain: Optional[str] = None,
        enforce_monotonic: bool = True,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "events.jsonl"
        self.meta_path = self.run_dir / "run_meta.json"
        self._custom_clock = clock is not None
        self.clock = clock or time.monotonic
        self.clock_ns = clock_ns
        self.contract_version = contract_version
        self.logical_session_id = logical_session_id
        self.clock_domain = clock_domain
        self.enforce_monotonic = enforce_monotonic
        self.events: List[RecordedEvent] = []
        self._seq = 0
        self._last_t_mono_ns: Optional[int] = None

    def capture_now(self) -> Tuple[float, int]:
        """Capture a single monotonic timestamp using this recorder's clock."""
        if self.clock_ns is not None:
            return capture_mono(clock_ns=self.clock_ns)
        if self._custom_clock:
            return capture_mono(clock=self.clock)
        return capture_mono()

    def _resolve_timestamps(
        self,
        t_mono: Optional[float],
        t_mono_ns: Optional[int],
    ) -> Tuple[float, int]:
        if t_mono_ns is not None and t_mono is not None:
            ns = _validate_t_mono_ns(t_mono_ns)
            sec = _validate_t_mono(t_mono)
            if abs(round(sec * _NS_PER_SECOND) - ns) > _MAX_FLOAT_NS_DRIFT:
                raise ValueError(
                    f"inconsistent pre-captured timestamps: t_mono={sec} vs t_mono_ns={ns}"
                )
            return sec, ns
        if t_mono_ns is not None:
            ns = _validate_t_mono_ns(t_mono_ns)
            return ns / _NS_PER_SECOND, ns
        if t_mono is not None:
            sec = _validate_t_mono(t_mono)
            return sec, round(sec * _NS_PER_SECOND)
        return self.capture_now()

    def emit(
        self,
        name: str,
        *,
        t_mono: Optional[float] = None,
        t_mono_ns: Optional[int] = None,
        t_wall_utc: Optional[str] = None,
        contract_version: Optional[str] = None,
        logical_session_id: Optional[str] = None,
        operation_id: Optional[str] = None,
        parent_operation_id: Optional[str] = None,
        attempt_id: Optional[str] = None,
        clock_domain: Optional[str] = None,
        **payload: Any,
    ) -> RecordedEvent:
        resolved_mono, resolved_ns = self._resolve_timestamps(t_mono, t_mono_ns)
        if (
            self.enforce_monotonic
            and self._last_t_mono_ns is not None
            and resolved_ns < self._last_t_mono_ns
        ):
            raise ValueError(
                f"non-monotonic event timestamp for {name!r}: "
                f"{resolved_ns} < {self._last_t_mono_ns}"
            )
        self._last_t_mono_ns = resolved_ns
        self._seq += 1
        event = RecordedEvent(
            seq=self._seq,
            name=name,
            t_mono=resolved_mono,
            t_mono_ns=resolved_ns,
            t_wall_utc=t_wall_utc or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            payload=payload,
            contract_version=(
                contract_version if contract_version is not None else self.contract_version
            ),
            logical_session_id=(
                logical_session_id
                if logical_session_id is not None
                else self.logical_session_id
            ),
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            attempt_id=attempt_id,
            clock_domain=clock_domain if clock_domain is not None else self.clock_domain,
        )
        self.events.append(event)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
        return event

    def write_meta(self, **meta: Any) -> None:
        payload = {"updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **meta}
        self.meta_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for event in self.events:
            out[event.name] = out.get(event.name, 0) + 1
        return out
