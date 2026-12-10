"""Resource sample parsing and idle-window integral accounting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ResourcePoint:
    t_mono: float
    cpu_usage_seconds: Optional[float] = None  # cumulative CPU time from cgroup
    memory_bytes: Optional[float] = None
    source: str = ""
    unavailable_reason: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


def integrate_cpu_seconds(points: List[ResourcePoint]) -> Optional[float]:
    """CPU-seconds consumed between first and last sample via cumulative usage deltas.

    Negative deltas (counter reset / cgroup identity change) are skipped from the
    integral and reported separately by ``summarize_window``; they are never
    replaced with zero fabricated consumption.
    """
    usable = [p for p in points if p.cpu_usage_seconds is not None]
    if len(usable) < 2:
        return None
    total = 0.0
    for a, b in zip(usable, usable[1:]):
        delta = float(b.cpu_usage_seconds) - float(a.cpu_usage_seconds)
        if delta >= 0:
            total += delta
    return total


def count_cpu_counter_resets(points: List[ResourcePoint]) -> int:
    usable = [p for p in points if p.cpu_usage_seconds is not None]
    resets = 0
    for a, b in zip(usable, usable[1:]):
        if float(b.cpu_usage_seconds) - float(a.cpu_usage_seconds) < 0:
            resets += 1
    return resets


def integrate_memory_gib_seconds(points: List[ResourcePoint]) -> Optional[float]:
    """Trapezoidal integral of memory occupancy → GiB-seconds.

    Missing samples are omitted; gaps are not filled with zeros.
    """
    usable = [p for p in points if p.memory_bytes is not None]
    if len(usable) < 2:
        return None
    gib_s = 0.0
    for a, b in zip(usable, usable[1:]):
        dt = b.t_mono - a.t_mono
        if dt <= 0:
            continue
        avg = 0.5 * (float(a.memory_bytes) + float(b.memory_bytes))
        gib_s += (avg / (1024.0**3)) * dt
    return gib_s


def summarize_window(points: List[ResourcePoint]) -> Dict[str, Any]:
    cpu = integrate_cpu_seconds(points)
    mem = integrate_memory_gib_seconds(points)
    unavailable = [p.unavailable_reason for p in points if p.unavailable_reason]
    sources = sorted({p.source for p in points if p.source})
    return {
        "sample_count": len(points),
        "usable_cpu_samples": sum(1 for p in points if p.cpu_usage_seconds is not None),
        "usable_memory_samples": sum(1 for p in points if p.memory_bytes is not None),
        "cpu_seconds": cpu,
        "memory_gib_seconds": mem,
        "cpu_counter_resets": count_cpu_counter_resets(points),
        "missing_cpu_samples": sum(1 for p in points if p.cpu_usage_seconds is None),
        "missing_memory_samples": sum(1 for p in points if p.memory_bytes is None),
        "unavailable_reasons": sorted(set(unavailable)),
        "source": sources[0] if len(sources) == 1 else "",
        "sources": sources,
    }
