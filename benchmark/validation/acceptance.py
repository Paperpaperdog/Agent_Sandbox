"""Event-evidence acceptance checker for Scenario A runs.

Distinguishes PASS / FAIL / BLOCKED from events.jsonl (+ optional exit code),
not from CLI return codes alone.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from benchmark.scenarios.scenario_a import CYCLES


EXPECTED_COMPLETED_STEPS = [end for _, end in CYCLES]
IDLE_GAP_TOLERANCE_S = 5.0


@dataclass
class AcceptanceResult:
    verdict: str  # PASS | FAIL | BLOCKED
    reasons: List[str] = field(default_factory=list)
    checks: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _load_events(run_dir: Path) -> List[Dict[str, Any]]:
    path = run_dir / "events.jsonl"
    if not path.exists():
        return []
    events: List[Dict[str, Any]] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"name": "_parse_error", "raw": line[:200]})
    return events


def _names(events: Sequence[Mapping[str, Any]]) -> List[str]:
    return [str(e.get("name") or e.get("event") or "") for e in events]


def _payload(event: Mapping[str, Any]) -> Dict[str, Any]:
    if "payload" in event and isinstance(event["payload"], Mapping):
        return dict(event["payload"])
    # EventRecorder may flatten fields at top level.
    return {k: v for k, v in event.items() if k not in {"name", "t_mono", "event"}}


def evaluate_events(
    events: Sequence[Mapping[str, Any]],
    *,
    mode: str,
    exit_code: Optional[int] = None,
    require_trace_verify: bool = True,
    idle_seconds: float = 243.0,
) -> AcceptanceResult:
    reasons: List[str] = []
    checks: Dict[str, Any] = {}
    names = _names(events)

    if not events:
        return AcceptanceResult(
            verdict="BLOCKED",
            reasons=["missing_events_jsonl"],
            checks={"event_count": 0},
        )

    if any(n == "_parse_error" for n in names):
        reasons.append("events_jsonl_parse_error")

    workload_ok = "workload_success" in names
    run_ok = "run_success" in names
    failed = "run_failure" in names
    checks["workload_success"] = workload_ok
    checks["run_success"] = run_ok
    checks["run_failure"] = failed

    terminals = [e for e in events if (e.get("name") or e.get("event")) == "replay_terminal"]
    completed_steps: List[Any] = []
    for term in terminals:
        raw = _payload(term).get("raw") or {}
        if not isinstance(raw, Mapping):
            raw = {}
        status = _payload(term).get("status") or raw.get("status")
        if status != "COMPLETED":
            reasons.append(f"replay_terminal_not_completed:{status}")
            continue
        if "exit_code" not in raw or "completed_step" not in raw:
            reasons.append("replay_exit_status_fields_missing")
            continue
        try:
            exit_c = int(raw["exit_code"])
            step = int(raw["completed_step"])
        except (TypeError, ValueError):
            reasons.append("replay_exit_status_invalid")
            continue
        if exit_c != 0:
            reasons.append(f"replay_exit_code_nonzero:{exit_c}")
        completed_steps.append(step)
    checks["completed_steps"] = completed_steps
    if completed_steps != EXPECTED_COMPLETED_STEPS:
        reasons.append(
            f"completed_steps_mismatch: got={completed_steps} "
            f"expected={EXPECTED_COMPLETED_STEPS}"
        )

    verifies = [e for e in events if (e.get("name") or e.get("event")) == "verify"]
    checks["verify_count"] = len(verifies)
    expected_verifies = 4 if mode == "reference" else 7
    # Idle: 4 post-replay + 3 post-idle checkpoint re-verifications recorded as
    # verify events only for post-replay; post-idle uses verify_cycle via phase
    # naming. Count "verify" events from driver.
    if mode == "reference" and len(verifies) != 4:
        reasons.append(f"verify_count_reference_expected_4_got_{len(verifies)}")
    if mode == "idle":
        # post-idle followup also emits verify events through _verify
        if len(verifies) < 7:
            reasons.append(f"verify_count_idle_expected_at_least_7_got_{len(verifies)}")

    for v in verifies:
        results = _payload(v).get("results") or []
        if isinstance(results, list) and any(
            isinstance(r, Mapping) and r.get("ok") is False for r in results
        ):
            reasons.append("verify_assertion_failed")

    if mode == "idle":
        idle_ends = [e for e in events if (e.get("name") or e.get("event")) == "idle_end"]
        checks["idle_windows"] = len(idle_ends)
        if len(idle_ends) != 3:
            reasons.append(f"idle_window_count_expected_3_got_{len(idle_ends)}")
        measured = []
        for e in idle_ends:
            m = float(_payload(e).get("measured_seconds") or 0.0)
            measured.append(m)
            if abs(m - idle_seconds) > IDLE_GAP_TOLERANCE_S:
                reasons.append(f"idle_duration_out_of_tolerance:{m}")
        checks["idle_measured_seconds"] = measured
        for metric in (
            "post_idle_checkpoint_verification_latency",
            "post_idle_followup_total",
            "post_idle_to_next_replay_completion",
        ):
            count = names.count(metric)
            checks[metric] = count
            if count != 3:
                reasons.append(f"{metric}_count_expected_3_got_{count}")
    else:
        if "idle_begin" in names:
            reasons.append("reference_mode_had_idle")

    if require_trace_verify:
        traces = [e for e in events if (e.get("name") or e.get("event")) == "trace_sha256_verify"]
        checks["trace_sha256_verify"] = len(traces)
        if not traces:
            reasons.append("trace_sha256_verify_missing")
        elif not all(_payload(e).get("ok") for e in traces):
            reasons.append("trace_sha256_verify_failed")

    releases = [e for e in events if (e.get("name") or e.get("event")) == "release"]
    checks["release_count"] = len(releases)
    if not releases:
        reasons.append("release_event_missing")
        logical = None
        physical = None
        unavailable = "release_event_missing"
    else:
        reclaim = _payload(releases[-1]).get("reclaim") or {}
        if not isinstance(reclaim, Mapping):
            reclaim = {}
        logical = reclaim.get("logical_deleted")
        physical = reclaim.get("physically_reclaimed")
        unavailable = reclaim.get("unavailable_reason")
        checks["logical_deleted"] = logical
        checks["physically_reclaimed"] = physical
        checks["reclaim_unavailable_reason"] = unavailable
        if logical is not True:
            reasons.append(f"logical_deleted_not_true:{logical!r}")

    if exit_code is not None:
        checks["exit_code"] = exit_code
        if exit_code != 0 and not failed and "run_failure" not in names:
            reasons.append(f"nonzero_exit_without_run_failure:{exit_code}")

    # Verdict classification.
    hard_fail_markers = (
        "replay_",
        "verify_assertion_failed",
        "verify_count_",
        "completed_steps_mismatch",
        "idle_window_count",
        "idle_duration_out_of_tolerance",
        "logical_deleted_not_true",
        "reference_mode_had_idle",
        "trace_sha256_verify_failed",
        "post_idle_",
    )
    blocked_markers = (
        "missing_events",
        "events_jsonl_parse_error",
        "release_event_missing",
        "trace_sha256_verify_missing",
        "cgroup_reclaim",
        "unavailable",
    )

    if failed or (exit_code not in (None, 0) and not workload_ok):
        verdict = "FAIL"
        if not reasons:
            reasons.append("run_failure_event_or_nonzero_exit")
    elif any(any(r.startswith(m) or m in r for m in hard_fail_markers) for r in reasons):
        verdict = "FAIL"
    elif not workload_ok or not run_ok:
        # Missing success evidence with no explicit failure → blocked / fail.
        if failed:
            verdict = "FAIL"
        elif "release_event_missing" in reasons or "missing_events_jsonl" in reasons:
            verdict = "BLOCKED"
        else:
            verdict = "FAIL"
            reasons.append("missing_workload_or_run_success")
    elif physical is False:
        verdict = "FAIL"
        reasons.append("physical_reclamation_failed")
    elif physical is None:
        # Logical delete OK but physical evidence unavailable → BLOCKED, not PASS.
        verdict = "BLOCKED"
        if "physical_reclaim_evidence_unavailable" not in reasons:
            reasons.append("physical_reclaim_evidence_unavailable")
    elif any(any(m in r for m in blocked_markers) for r in reasons):
        verdict = "BLOCKED"
    elif reasons:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    return AcceptanceResult(verdict=verdict, reasons=reasons, checks=checks)


def evaluate_run_dir(
    run_dir: Path | str,
    *,
    mode: Optional[str] = None,
    exit_code: Optional[int] = None,
    require_trace_verify: bool = True,
    idle_seconds: float = 243.0,
) -> AcceptanceResult:
    root = Path(run_dir)
    events = _load_events(root)
    if mode is None:
        meta_path = root / "run_meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())
            mode = str(meta.get("mode") or "reference")
        else:
            mode = "reference"
    if exit_code is None:
        exit_path = Path(str(root) + ".exit_code")
        if exit_path.exists():
            try:
                exit_code = int(exit_path.read_text().strip())
            except ValueError:
                exit_code = None
    return evaluate_events(
        events,
        mode=mode,
        exit_code=exit_code,
        require_trace_verify=require_trace_verify,
        idle_seconds=idle_seconds,
    )
