"""Resource sample parsing and idle-window integral accounting."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ResourcePoint:
    t_mono: float
    cpu_usage_seconds: Optional[float] = None  # cumulative CPU time from cgroup
    memory_bytes: Optional[float] = None
    source: str = ""
    unavailable_reason: str = ""
    cgroup_identity: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _identity(point: ResourcePoint) -> str:
    if point.cgroup_identity:
        return point.cgroup_identity
    raw = point.raw or {}
    if raw.get("cgroup_identity"):
        return str(raw["cgroup_identity"])
    uid = str(raw.get("uid") or "")
    path = str(raw.get("cgroup_path") or "")
    if uid or path:
        return f"{uid}:{path}"
    return ""


def _boundary_reason(a: ResourcePoint, b: ResourcePoint) -> str:
    """Why an a→b interval must not be integrated (empty if compatible)."""
    id_a, id_b = _identity(a), _identity(b)
    if id_a and id_b and id_a != id_b:
        return "cgroup_identity_change"
    if a.source and b.source and a.source != b.source:
        return "source_mismatch"
    return ""


def integrate_cpu_seconds(points: List[ResourcePoint]) -> Optional[float]:
    """CPU-seconds over contiguous compatible samples only.

    Missing samples, counter resets, and cgroup identity changes break the
    segment; intervals are never zero-filled or bridged.
    """
    if len(points) < 2:
        return None
    total = 0.0
    contributed = False
    prev: Optional[ResourcePoint] = None
    for point in points:
        if point.cpu_usage_seconds is None:
            prev = None
            continue
        if prev is not None:
            if _boundary_reason(prev, point):
                prev = point
                continue
            dt = float(point.t_mono) - float(prev.t_mono)
            if dt <= 0:
                prev = point
                continue
            delta = float(point.cpu_usage_seconds) - float(prev.cpu_usage_seconds)
            if delta < 0:
                prev = point
                continue
            total += delta
            contributed = True
        prev = point
    return total if contributed else None


def count_cpu_counter_resets(points: List[ResourcePoint]) -> int:
    resets = 0
    for a, b in zip(points, points[1:]):
        if a.cpu_usage_seconds is None or b.cpu_usage_seconds is None:
            continue
        if float(b.cpu_usage_seconds) - float(a.cpu_usage_seconds) < 0:
            resets += 1
    return resets


def count_cgroup_identity_changes(points: List[ResourcePoint]) -> int:
    changes = 0
    for a, b in zip(points, points[1:]):
        id_a, id_b = _identity(a), _identity(b)
        if id_a and id_b and id_a != id_b:
            changes += 1
    return changes


def integrate_memory_gib_seconds(points: List[ResourcePoint]) -> Optional[float]:
    """Trapezoidal GiB-seconds over contiguous compatible samples only."""
    if len(points) < 2:
        return None
    gib_s = 0.0
    contributed = False
    prev: Optional[ResourcePoint] = None
    for point in points:
        if point.memory_bytes is None:
            prev = None
            continue
        if prev is not None:
            if _boundary_reason(prev, point):
                prev = point
                continue
            dt = point.t_mono - prev.t_mono
            if dt <= 0:
                prev = point
                continue
            avg = 0.5 * (float(prev.memory_bytes) + float(point.memory_bytes))
            gib_s += (avg / (1024.0**3)) * dt
            contributed = True
        prev = point
    return gib_s if contributed else None


def measurement_coverage(
    points: List[ResourcePoint],
    *,
    window_duration_s: Optional[float] = None,
) -> Dict[str, Any]:
    """Report which idle intervals produced valid integrable measurements."""
    if not points:
        denom = float(window_duration_s) if window_duration_s is not None else 0.0
        return {
            "span_seconds": 0.0,
            "window_duration_s": denom,
            "valid_cpu_seconds": 0.0,
            "valid_memory_seconds": 0.0,
            "cpu_coverage_ratio": (0.0 if window_duration_s is not None and denom > 0 else None),
            "memory_coverage_ratio": (0.0 if window_duration_s is not None and denom > 0 else None),
            "skipped_intervals": [],
            "skipped_interval_count": 0,
        }
    span = float(points[-1].t_mono - points[0].t_mono)
    denom = float(window_duration_s) if window_duration_s is not None else span
    valid_cpu = 0.0
    valid_mem = 0.0
    skipped: List[Dict[str, Any]] = []
    for a, b in zip(points, points[1:]):
        dt = float(b.t_mono - a.t_mono)
        if dt <= 0:
            for metric in ("cpu", "memory"):
                skipped.append(
                    {
                        "metric": metric,
                        "t0": a.t_mono,
                        "t1": b.t_mono,
                        "dt": dt,
                        "reason": "non_positive_dt",
                        "cgroup_identity_a": _identity(a),
                        "cgroup_identity_b": _identity(b),
                    }
                )
            continue
        boundary = _boundary_reason(a, b)
        cpu_ok = (
            not boundary
            and a.cpu_usage_seconds is not None
            and b.cpu_usage_seconds is not None
            and float(b.cpu_usage_seconds) - float(a.cpu_usage_seconds) >= 0
        )
        mem_ok = (
            not boundary
            and a.memory_bytes is not None
            and b.memory_bytes is not None
        )
        if cpu_ok:
            valid_cpu += dt
        else:
            reason = boundary
            if not reason:
                if a.cpu_usage_seconds is None or b.cpu_usage_seconds is None:
                    reason = "missing_sample"
                else:
                    reason = "counter_reset"
            skipped.append(
                {
                    "metric": "cpu",
                    "t0": a.t_mono,
                    "t1": b.t_mono,
                    "dt": dt,
                    "reason": reason,
                    "cgroup_identity_a": _identity(a),
                    "cgroup_identity_b": _identity(b),
                }
            )
        if mem_ok:
            valid_mem += dt
        else:
            reason = boundary or "missing_sample"
            skipped.append(
                {
                    "metric": "memory",
                    "t0": a.t_mono,
                    "t1": b.t_mono,
                    "dt": dt,
                    "reason": reason,
                    "cgroup_identity_a": _identity(a),
                    "cgroup_identity_b": _identity(b),
                }
            )
    return {
        "span_seconds": span,
        "window_duration_s": denom,
        "valid_cpu_seconds": valid_cpu,
        "valid_memory_seconds": valid_mem,
        "cpu_coverage_ratio": (valid_cpu / denom) if denom > 0 else None,
        "memory_coverage_ratio": (valid_mem / denom) if denom > 0 else None,
        "skipped_intervals": skipped,
        "skipped_interval_count": len(skipped),
    }


def serialize_points(points: List[ResourcePoint]) -> List[Dict[str, Any]]:
    """Persist raw timestamped samples including identity and source."""
    out: List[Dict[str, Any]] = []
    for p in points:
        row = p.to_dict()
        if not row.get("cgroup_identity"):
            row["cgroup_identity"] = _identity(p)
        out.append(row)
    return out


def summarize_window(
    points: List[ResourcePoint],
    *,
    window_duration_s: Optional[float] = None,
) -> Dict[str, Any]:
    cpu = integrate_cpu_seconds(points)
    mem = integrate_memory_gib_seconds(points)
    unavailable = [p.unavailable_reason for p in points if p.unavailable_reason]
    sources = sorted({p.source for p in points if p.source})
    identities = sorted({_identity(p) for p in points if _identity(p)})
    coverage = measurement_coverage(points, window_duration_s=window_duration_s)
    return {
        "sample_count": len(points),
        "usable_cpu_samples": sum(1 for p in points if p.cpu_usage_seconds is not None),
        "usable_memory_samples": sum(1 for p in points if p.memory_bytes is not None),
        "cpu_seconds": cpu,
        "memory_gib_seconds": mem,
        "cpu_counter_resets": count_cpu_counter_resets(points),
        "cgroup_identity_changes": count_cgroup_identity_changes(points),
        "missing_cpu_samples": sum(1 for p in points if p.cpu_usage_seconds is None),
        "missing_memory_samples": sum(1 for p in points if p.memory_bytes is None),
        "unavailable_reasons": sorted(set(unavailable)),
        "source": sources[0] if len(sources) == 1 else "",
        "sources": sources,
        "cgroup_identities": identities,
        "measurement_coverage": coverage,
        "integrals_valid": coverage.get("skipped_interval_count", 0) == 0
        and cpu is not None
        and mem is not None,
    }
