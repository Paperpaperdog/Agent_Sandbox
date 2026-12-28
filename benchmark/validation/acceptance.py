"""Event-evidence acceptance checker for Scenario A runs.

Distinguishes PASS / FAIL / BLOCKED from events.jsonl (+ optional exit code),
not from CLI return codes alone. Separates workload correctness from
measurement completeness: missing mandatory evidence cannot produce PASS.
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
    return {k: v for k, v in event.items() if k not in {"name", "t_mono", "event", "seq"}}


def _event_name(event: Mapping[str, Any]) -> str:
    return str(event.get("name") or event.get("event") or "")


def _assertion_results_ok(results: Any) -> tuple[bool, str]:
    if not isinstance(results, list) or not results:
        return False, "verify_results_missing_or_empty"
    for item in results:
        if not isinstance(item, Mapping):
            return False, "verify_results_invalid_entry"
        if "ok" not in item:
            return False, "verify_results_missing_ok_field"
        if item.get("ok") is not True:
            return False, "verify_assertion_failed"
        if not item.get("assertion_id"):
            return False, "verify_results_missing_assertion_id"
    return True, ""


def _check_replay_verify_ordering(
    events: Sequence[Mapping[str, Any]],
    *,
    mode: str,
) -> List[str]:
    """Require acquire → (idle?) → replay_submit → replay_terminal → verify per cycle."""
    reasons: List[str] = []
    names = _names(events)
    if "acquire" not in names and "acquire_end" not in names:
        reasons.append("ordering_missing_acquire")
    # Walk a simplified state machine over high-level markers.
    state = "start"
    terminals_seen = 0
    verifies_after_replay = 0
    for event in events:
        name = _event_name(event)
        if name in {"acquire", "acquire_end"} and state == "start":
            state = "acquired"
        elif name == "idle_begin":
            if mode == "reference":
                reasons.append("reference_mode_had_idle")
            if state not in {"verified", "acquired"} and terminals_seen == 0:
                # idle only allowed between cycles after at least one verify
                if terminals_seen == 0:
                    reasons.append("ordering_idle_before_first_replay")
            state = "idle"
        elif name == "idle_end" and state == "idle":
            state = "post_idle"
        elif name == "replay_submit":
            if state not in {"acquired", "verified", "post_idle"}:
                reasons.append(f"ordering_replay_from_state_{state}")
            state = "submitted"
        elif name == "replay_terminal":
            if state != "submitted":
                reasons.append("ordering_terminal_without_submit")
            terminals_seen += 1
            state = "terminal"
        elif name == "verify":
            if state not in {"terminal", "post_idle", "verified"}:
                # post-idle followup verify may occur from post_idle before next replay
                if state == "post_idle":
                    pass
                elif state != "terminal":
                    reasons.append(f"ordering_verify_from_state_{state}")
            if state == "terminal":
                verifies_after_replay += 1
            state = "verified"
    if terminals_seen != 4:
        reasons.append(f"ordering_terminal_count_expected_4_got_{terminals_seen}")
    if verifies_after_replay < 4:
        reasons.append(
            f"ordering_post_replay_verify_count_expected_4_got_{verifies_after_replay}"
        )
    return reasons


def evaluate_events(
    events: Sequence[Mapping[str, Any]],
    *,
    mode: str,
    exit_code: Optional[int] = None,
    require_trace_verify: bool = True,
    idle_seconds: float = 243.0,
    run_meta: Optional[Mapping[str, Any]] = None,
) -> AcceptanceResult:
    reasons: List[str] = []
    measurement_reasons: List[str] = []
    checks: Dict[str, Any] = {
        "workload_correctness": {},
        "measurement_completeness": {},
    }
    names = _names(events)
    meta = dict(run_meta or {})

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

    # Provenance evidence.
    acquire_events = [e for e in events if _event_name(e) == "acquire"]
    acquire_meta = {}
    if acquire_events:
        acquire_meta = _payload(acquire_events[0]).get("meta") or {}
        if not isinstance(acquire_meta, Mapping):
            acquire_meta = {}
    image = acquire_meta.get("image") or meta.get("image")
    digest_label = (
        acquire_meta.get("digest_label")
        or meta.get("digest_label")
        or meta.get("provenance_label")
    )
    checks["provenance"] = {
        "image": image,
        "digest_label": digest_label,
        "configured_trace_sha256": meta.get("configured_trace_sha256")
        or meta.get("trace_sha256"),
    }
    if not image:
        measurement_reasons.append("provenance_image_missing")
    if not digest_label:
        measurement_reasons.append("provenance_digest_label_missing")

    terminals = [e for e in events if _event_name(e) == "replay_terminal"]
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

    verifies = [e for e in events if _event_name(e) == "verify"]
    checks["verify_count"] = len(verifies)
    if mode == "reference" and len(verifies) != 4:
        reasons.append(f"verify_count_reference_expected_4_got_{len(verifies)}")
    if mode in {"idle", "explicit_suspend_resume"} and len(verifies) < 7:
        reasons.append(f"verify_count_idle_expected_at_least_7_got_{len(verifies)}")
    if mode == "explicit_suspend_resume":
        suspended = [e for e in events if _event_name(e) == "sandbox_suspended"]
        resumed = [e for e in events if _event_name(e) == "sandbox_resumed"]
        checks["sandbox_suspended_count"] = len(suspended)
        checks["sandbox_resumed_count"] = len(resumed)
        if len(suspended) != 3:
            reasons.append(f"sandbox_suspended_count_expected_3_got_{len(suspended)}")
        if len(resumed) != 3:
            reasons.append(f"sandbox_resumed_count_expected_3_got_{len(resumed)}")

    for v in verifies:
        ok, reason = _assertion_results_ok(_payload(v).get("results"))
        if not ok:
            reasons.append(reason)

    reasons.extend(_check_replay_verify_ordering(events, mode=mode))

    lifecycle = [e for e in events if _event_name(e) == "lifecycle_observe"]
    checks["lifecycle_observe_count"] = len(lifecycle)
    if not lifecycle:
        measurement_reasons.append("lifecycle_observe_missing")

    resources = [e for e in events if _event_name(e) == "resource_sample"]
    checks["resource_sample_count"] = len(resources)
    usable_resource_samples = 0
    if not resources:
        measurement_reasons.append("resource_sample_missing")
    else:
        has_source = False
        for e in resources:
            sample = _payload(e).get("sample") or {}
            if not isinstance(sample, Mapping):
                continue
            if sample.get("source") or sample.get("unavailable_reason"):
                has_source = True
            cpu = sample.get("cpu_usage_seconds")
            mem = sample.get("memory_bytes")
            if isinstance(cpu, (int, float)) or isinstance(mem, (int, float)):
                usable_resource_samples += 1
        checks["usable_resource_samples"] = usable_resource_samples
        if not has_source:
            measurement_reasons.append("resource_sample_source_missing")
        if usable_resource_samples < 1:
            measurement_reasons.append("usable_resource_measurement_missing")

    if mode in {"idle", "explicit_suspend_resume"}:
        idle_ends = [e for e in events if _event_name(e) == "idle_end"]
        checks["idle_windows"] = len(idle_ends)
        if len(idle_ends) != 3:
            reasons.append(f"idle_window_count_expected_3_got_{len(idle_ends)}")
        measured = []
        for e in idle_ends:
            payload = _payload(e)
            m = float(payload.get("measured_seconds") or 0.0)
            measured.append(m)
            if abs(m - idle_seconds) > IDLE_GAP_TOLERANCE_S:
                reasons.append(f"idle_duration_out_of_tolerance:{m}")
            raw_samples = payload.get("raw_resource_samples")
            if not isinstance(raw_samples, list) or not raw_samples:
                measurement_reasons.append("idle_raw_resource_samples_missing")
            else:
                usable_cpu = 0
                usable_mem = 0
                for sample in raw_samples:
                    if not isinstance(sample, Mapping):
                        measurement_reasons.append("idle_raw_sample_invalid")
                        break
                    if "t_mono" not in sample:
                        measurement_reasons.append("idle_raw_sample_missing_t_mono")
                        break
                    if isinstance(sample.get("cpu_usage_seconds"), (int, float)):
                        usable_cpu += 1
                    if isinstance(sample.get("memory_bytes"), (int, float)):
                        usable_mem += 1
                else:
                    if usable_cpu < 2:
                        measurement_reasons.append("idle_usable_cpu_samples_insufficient")
                    if usable_mem < 2:
                        measurement_reasons.append("idle_usable_memory_samples_insufficient")
            coverage = payload.get("measurement_coverage") or (
                (payload.get("resource_integrals") or {}).get("measurement_coverage")
            )
            if not isinstance(coverage, Mapping):
                measurement_reasons.append("idle_measurement_coverage_missing")
            else:
                valid_cpu = coverage.get("valid_cpu_seconds")
                valid_mem = coverage.get("valid_memory_seconds")
                cpu_ratio = coverage.get("cpu_coverage_ratio")
                mem_ratio = coverage.get("memory_coverage_ratio")
                if not isinstance(valid_cpu, (int, float)) or float(valid_cpu) <= 0:
                    measurement_reasons.append("idle_valid_cpu_coverage_missing")
                if not isinstance(valid_mem, (int, float)) or float(valid_mem) <= 0:
                    measurement_reasons.append("idle_valid_memory_coverage_missing")
                if not isinstance(cpu_ratio, (int, float)) or float(cpu_ratio) <= 0:
                    measurement_reasons.append("idle_cpu_coverage_ratio_invalid")
                if not isinstance(mem_ratio, (int, float)) or float(mem_ratio) <= 0:
                    measurement_reasons.append("idle_memory_coverage_ratio_invalid")
            integrals = payload.get("resource_integrals") or {}
            if not isinstance(integrals, Mapping):
                measurement_reasons.append("idle_resource_integrals_missing")
            else:
                if not isinstance(integrals.get("cpu_seconds"), (int, float)):
                    measurement_reasons.append("idle_cpu_seconds_integral_missing")
                if not isinstance(integrals.get("memory_gib_seconds"), (int, float)):
                    measurement_reasons.append("idle_memory_gib_seconds_integral_missing")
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
        traces = [e for e in events if _event_name(e) == "trace_sha256_verify"]
        checks["trace_sha256_verify"] = len(traces)
        if not traces:
            measurement_reasons.append("trace_sha256_verify_missing")
        elif not all(_payload(e).get("ok") for e in traces):
            reasons.append("trace_sha256_verify_failed")

    releases = [e for e in events if _event_name(e) == "release"]
    checks["release_count"] = len(releases)
    logical = None
    physical = None
    unavailable = None
    if not releases:
        reasons.append("release_event_missing")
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
        if exit_code != 0 and not failed:
            reasons.append(f"nonzero_exit_without_run_failure:{exit_code}")

    workload_fail = [
        r
        for r in reasons
        if any(
            r.startswith(p) or p in r
            for p in (
                "replay_",
                "verify_assertion_failed",
                "verify_results_",
                "verify_count_",
                "completed_steps_mismatch",
                "idle_window_count",
                "idle_duration_out_of_tolerance",
                "sandbox_suspended_count_",
                "sandbox_resumed_count_",
                "logical_deleted_not_true",
                "reference_mode_had_idle",
                "trace_sha256_verify_failed",
                "post_idle_",
                "ordering_",
                "run_failure",
                "nonzero_exit",
            )
        )
    ]
    checks["workload_correctness"] = {
        "ok": bool(workload_ok and run_ok and not failed and not workload_fail),
        "workload_success": workload_ok,
        "run_success": run_ok,
        "issues": workload_fail,
    }
    checks["measurement_completeness"] = {
        "ok": not measurement_reasons,
        "issues": list(measurement_reasons),
    }

    all_reasons = list(dict.fromkeys([*reasons, *measurement_reasons]))

    # Verdict classification.
    if failed or (exit_code not in (None, 0) and not workload_ok):
        verdict = "FAIL"
        if not all_reasons:
            all_reasons.append("run_failure_event_or_nonzero_exit")
    elif workload_fail:
        verdict = "FAIL"
    elif not workload_ok or not run_ok:
        if "release_event_missing" in all_reasons or "missing_events_jsonl" in all_reasons:
            verdict = "BLOCKED"
        else:
            verdict = "FAIL"
            all_reasons.append("missing_workload_or_run_success")
    elif physical is False:
        verdict = "FAIL"
        all_reasons.append("physical_reclamation_failed")
    elif physical is None:
        verdict = "BLOCKED"
        if "physical_reclaim_evidence_unavailable" not in all_reasons:
            all_reasons.append("physical_reclaim_evidence_unavailable")
    elif measurement_reasons:
        # Workload may be correct, but missing measurement evidence blocks PASS.
        verdict = "BLOCKED"
    elif all_reasons:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    return AcceptanceResult(verdict=verdict, reasons=all_reasons, checks=checks)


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
    meta: Dict[str, Any] = {}
    meta_path = root / "run_meta.json"
    if meta_path.exists():
        try:
            loaded = json.loads(meta_path.read_text())
            if isinstance(loaded, dict):
                meta = loaded
        except json.JSONDecodeError:
            meta = {}
    if mode is None:
        mode = str(meta.get("mode") or "reference")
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
        run_meta=meta,
    )
