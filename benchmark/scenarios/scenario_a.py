"""Scenario A orchestration (reference, A0 zero-gap, A1 native-idle, A2 explicit suspend/resume).

Lifecycle boundaries follow Measurement Contract v2 (single-capture driver
monotonic clock, explicit request/confirmation milestones LC01–LC11, one-time
adapter ``prepare()`` outside timed acquisition, and benchmark diagnostics
outside LC02/LC05) while preserving v1 event names for backward compatibility.

Modes:
- ``reference`` (``reference_mode=True``): 4 cycles with no idle gaps or return
  re-verification.
- ``zero_gap_control`` (A0): same transport pause/reconnect and prior-checkpoint
  re-verification as A1 with 0 s programmed wait (records actual gap).
- ``native_idle`` (A1): application idle clock starts at the previous verified
  ``segment_checkpoint_pass``; pauses client transport without shifting the
  deadline, passively observes until ``prior_checkpoint_pass + D``, then emits
  ``return_request`` before reconnect + prior-checkpoint verification.
- ``explicit_suspend_resume`` (A2): pauses transport, calls ``suspend_sandbox``,
  emits ``suspended_confirmed`` (LC08), starts the ``D``-second suspended
  residence timer ONLY after ``suspended_confirmed``, and on return calls
  ``resume_sandbox`` FIRST (LC09), then ``ensure_transport``, then
  prior-checkpoint verification (LC06).
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from benchmark.adapters.base import JobHandle, LogicalHandle, PlatformAdapter
from benchmark.metrics.recorder import (
    DEFAULT_CLOCK_DOMAIN,
    EventRecorder,
    capture_mono,
    duration_ms,
    duration_s,
)
from benchmark.metrics.resources import (
    ResourcePoint,
    serialize_points,
    summarize_window,
)
from benchmark.verifiers import django_11099 as verifier


CYCLES: Sequence[tuple[int, int]] = ((1, 4), (5, 8), (9, 12), (13, 15))

CONTRACT_VERSION = "v2"
EXPERIMENT_NATIVE_IDLE = "native_idle"
EXPERIMENT_ZERO_GAP_CONTROL = "zero_gap_control"
EXPERIMENT_EXPLICIT_SUSPEND_RESUME = "explicit_suspend_resume"

_NS_PER_SECOND = 1_000_000_000


def _health_is_ready(payload: Any) -> bool:
    """Return True when a health payload confirms common replay service readiness."""
    if not isinstance(payload, Mapping):
        return False
    if payload.get("failure_class"):
        return False
    status = str(payload.get("status") or "").strip().lower()
    if status in {"up", "ok", "healthy", "ready"}:
        return True
    if payload.get("ok") is True:
        return True
    if "last_completed_step" in payload:
        return True
    return False


@dataclass
class ScenarioAConfig:
    idle_seconds: float = 243.0
    reference_mode: bool = True  # True => zero extra idle, no return re-verify
    experiment_kind: str = EXPERIMENT_NATIVE_IDLE
    replay_deadline_s: float = 3600.0
    poll_interval_s: float = 0.5
    lifecycle_poll_interval_s: float = 5.0
    resource_sample_interval_s: float = 5.0
    disable_internal_sleep: bool = True
    digest_label: str = "not_digest_verified_path_c_regen"
    run_id: str = ""
    in_sandbox_django_checks: bool = True
    require_replay_exit_status: bool = False


@dataclass
class Event:
    name: str
    t_mono: float
    payload: Dict[str, Any] = field(default_factory=dict)
    t_mono_ns: Optional[int] = None
    operation_id: Optional[str] = None
    parent_operation_id: Optional[str] = None
    attempt_id: Optional[str] = None
    clock_domain: str = DEFAULT_CLOCK_DOMAIN


class ScenarioADriver:
    def __init__(
        self,
        adapter: PlatformAdapter,
        config: ScenarioAConfig,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
        recorder: Optional[EventRecorder] = None,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.adapter = adapter
        self.config = config
        self.clock = clock
        self.sleeper = sleeper
        self.recorder = recorder
        self.wall_clock = wall_clock
        self.events: List[Event] = []
        if not self.config.run_id:
            self.config.run_id = uuid.uuid4().hex[:12]

    def _capture_now(self) -> Tuple[float, int]:
        """Single-capture monotonic timestamp shared across event & recorder."""
        return capture_mono(clock=self.clock)

    def _event(
        self,
        name: str,
        *,
        t_mono: Optional[float] = None,
        t_mono_ns: Optional[int] = None,
        operation_id: Optional[str] = None,
        parent_operation_id: Optional[str] = None,
        attempt_id: Optional[str] = None,
        **payload: Any,
    ) -> Event:
        if t_mono_ns is None and t_mono is None:
            t_mono, t_mono_ns = self._capture_now()
        elif t_mono_ns is None:
            t_mono = float(t_mono)
            t_mono_ns = round(t_mono * _NS_PER_SECOND)
        elif t_mono is None:
            t_mono = t_mono_ns / _NS_PER_SECOND

        merged = {
            "run_id": self.config.run_id,
            "digest_label": self.config.digest_label,
            **payload,
        }
        event = Event(
            name=name,
            t_mono=t_mono,
            t_mono_ns=t_mono_ns,
            payload=merged,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            attempt_id=attempt_id,
            clock_domain=DEFAULT_CLOCK_DOMAIN,
        )
        self.events.append(event)
        if self.recorder is not None:
            emit_kwargs: Dict[str, Any] = {
                "t_mono": t_mono,
                "t_mono_ns": t_mono_ns,
                "operation_id": operation_id,
                "parent_operation_id": parent_operation_id,
                "attempt_id": attempt_id,
            }
            if self.recorder.contract_version is not None:
                emit_kwargs["contract_version"] = self.recorder.contract_version
                emit_kwargs["logical_session_id"] = (
                    self.recorder.logical_session_id or self.config.run_id
                )
                emit_kwargs["clock_domain"] = (
                    self.recorder.clock_domain or DEFAULT_CLOCK_DOMAIN
                )
            self.recorder.emit(name, **emit_kwargs, **merged)
        return event

    def _phase_timed(
        self,
        name: str,
        fn: Callable[[], Any],
        *,
        operation_id: Optional[str] = None,
        parent_operation_id: Optional[str] = None,
        t_start: Optional[float] = None,
        t_start_ns: Optional[int] = None,
    ) -> Tuple[Any, float, int]:
        if t_start_ns is None and t_start is None:
            t0_mono, t0_ns = self._capture_now()
        elif t_start_ns is None:
            t0_mono = float(t_start)
            t0_ns = round(t0_mono * _NS_PER_SECOND)
        elif t_start is None:
            t0_ns = t_start_ns
            t0_mono = t0_ns / _NS_PER_SECOND
        else:
            t0_mono, t0_ns = t_start, t_start_ns

        t0_wall = self.wall_clock()
        self._event(
            f"{name}_begin",
            t_mono=t0_mono,
            t_mono_ns=t0_ns,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            t_wall=t0_wall,
        )
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001
            t1_mono, t1_ns = self._capture_now()
            self._event(
                f"{name}_end",
                t_mono=t1_mono,
                t_mono_ns=t1_ns,
                operation_id=operation_id,
                parent_operation_id=parent_operation_id,
                ok=False,
                error=str(exc),
                duration_s=duration_s(t0_ns, t1_ns),
                duration_ms=duration_ms(t0_ns, t1_ns),
                t_wall_end=self.wall_clock(),
            )
            raise
        t1_mono, t1_ns = self._capture_now()
        self._event(
            f"{name}_end",
            t_mono=t1_mono,
            t_mono_ns=t1_ns,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            ok=True,
            duration_s=duration_s(t0_ns, t1_ns),
            duration_ms=duration_ms(t0_ns, t1_ns),
            t_wall_end=self.wall_clock(),
        )
        return result, t1_mono, t1_ns

    def _phase(
        self,
        name: str,
        fn: Callable[[], Any],
        *,
        operation_id: Optional[str] = None,
        parent_operation_id: Optional[str] = None,
        t_start: Optional[float] = None,
        t_start_ns: Optional[int] = None,
    ) -> Any:
        result, _, _ = self._phase_timed(
            name,
            fn,
            operation_id=operation_id,
            parent_operation_id=parent_operation_id,
            t_start=t_start,
            t_start_ns=t_start_ns,
        )
        return result

    def _observe_lifecycle(self, handle: LogicalHandle, where: str) -> None:
        observe = getattr(self.adapter, "observe_lifecycle", None)
        if not callable(observe):
            return
        try:
            snap = observe(handle)
            self._event("lifecycle_observe", where=where, snapshot=snap)
        except Exception as exc:  # noqa: BLE001
            self._event(
                "lifecycle_observe",
                where=where,
                failure_class="observation_failure",
                error=str(exc),
            )

    def _sample_point(self, handle: LogicalHandle) -> ResourcePoint:
        sample = getattr(self.adapter, "sample_resources", None)
        t_start = self.clock()
        if not callable(sample):
            t_end = self.clock()
            return ResourcePoint(
                t_mono=t_end,
                unavailable_reason="adapter_has_no_sample_resources",
                raw={
                    "sample_start_t_mono": t_start,
                    "sample_duration_s": max(0.0, t_end - t_start),
                },
            )
        try:
            raw = sample(handle) or {}
        except Exception as exc:  # noqa: BLE001
            t_end = self.clock()
            return ResourcePoint(
                t_mono=t_end,
                unavailable_reason=f"sample_exception:{exc}",
                raw={
                    "sample_start_t_mono": t_start,
                    "sample_duration_s": max(0.0, t_end - t_start),
                },
            )
        t_end = self.clock()
        sample_dur = max(0.0, t_end - t_start)
        raw_out = dict(raw)
        raw_out["sample_start_t_mono"] = t_start
        raw_out["sample_duration_s"] = sample_dur
        reason = str(raw_out.get("unavailable_reason") or "")
        cpu = raw_out.get("cpu_usage_seconds")
        mem = raw_out.get("memory_bytes")
        identity = str(
            raw_out.get("cgroup_identity")
            or (
                f"{raw_out.get('uid') or ''}:{raw_out.get('cgroup_path') or ''}"
                if (raw_out.get("uid") or raw_out.get("cgroup_path"))
                else ""
            )
        )
        return ResourcePoint(
            t_mono=t_end,
            cpu_usage_seconds=float(cpu) if cpu is not None else None,
            memory_bytes=float(mem) if mem is not None else None,
            source=str(raw_out.get("source") or ""),
            unavailable_reason=reason,
            cgroup_identity=identity,
            raw=raw_out,
        )

    def _sample(self, handle: LogicalHandle, where: str) -> None:
        point = self._sample_point(handle)
        sample = dict(point.raw) if point.raw else {}
        sample.setdefault("unavailable_reason", point.unavailable_reason)
        sample.setdefault("cpu_usage_seconds", point.cpu_usage_seconds)
        sample.setdefault("memory_bytes", point.memory_bytes)
        sample.setdefault("source", point.source)
        sample.setdefault("cgroup_identity", point.cgroup_identity)
        sample["t_mono"] = point.t_mono
        self._event(
            "resource_sample",
            t_mono=point.t_mono,
            where=where,
            sample=sample,
            sample_duration_s=sample.get("sample_duration_s", 0.0),
        )

    def _idle(
        self,
        handle: LogicalHandle,
        *,
        gap_index: int,
        prior_checkpoint_mono: float,
        prior_checkpoint_ns: int,
    ) -> Dict[str, Any]:
        """Execute A0 zero-gap, A1 native-idle, or A2 explicit-suspend gap."""
        pause = getattr(self.adapter, "pause_transport", None)
        suspend = getattr(self.adapter, "suspend_sandbox", None)

        is_zero_gap = self.config.experiment_kind == EXPERIMENT_ZERO_GAP_CONTROL
        is_explicit = self.config.experiment_kind == EXPERIMENT_EXPLICIT_SUSPEND_RESUME
        requested_idle_s = 0.0 if is_zero_gap else float(self.config.idle_seconds)

        t_begin, t_begin_ns = self._capture_now()
        self._event(
            "idle_begin",
            t_mono=t_begin,
            t_mono_ns=t_begin_ns,
            gap_index=gap_index,
            seconds=requested_idle_s,
            experiment_kind=self.config.experiment_kind,
            anchor_t_mono=prior_checkpoint_mono,
            anchor_t_mono_ns=prior_checkpoint_ns,
            t_wall=self.wall_clock(),
        )
        if callable(pause):
            pause()
            self._event("transport_paused", gap_index=gap_index)

        suspended_confirmed_mono: Optional[float] = None
        suspended_confirmed_ns: Optional[int] = None
        lc08_ms: Optional[float] = None
        if is_explicit and callable(suspend):
            sus_op_id = f"{self.config.run_id}:gap_{gap_index}:suspend"
            t_sus_req, t_sus_req_ns = self._capture_now()
            self._event(
                "suspend_request",
                t_mono=t_sus_req,
                t_mono_ns=t_sus_req_ns,
                operation_id=sus_op_id,
                gap_index=gap_index,
            )
            try:
                detail = suspend(handle) or {}
            except Exception as exc:  # noqa: BLE001
                self._event(
                    "sandbox_suspend_error",
                    operation_id=sus_op_id,
                    gap_index=gap_index,
                    error=str(exc),
                )
                raise
            t_sus_conf, t_sus_conf_ns = self._capture_now()
            suspended_confirmed_mono, suspended_confirmed_ns = t_sus_conf, t_sus_conf_ns
            lc08_ms = duration_ms(t_sus_req_ns, t_sus_conf_ns)
            self._event(
                "suspended_confirmed",
                t_mono=t_sus_conf,
                t_mono_ns=t_sus_conf_ns,
                operation_id=sus_op_id,
                gap_index=gap_index,
                detail=detail,
                lc08_ms=lc08_ms,
            )
            # v1-compatible event at identical timestamp.
            self._event(
                "sandbox_suspended",
                t_mono=t_sus_conf,
                t_mono_ns=t_sus_conf_ns,
                operation_id=sus_op_id,
                gap_index=gap_index,
                detail=detail,
                lc08_ms=lc08_ms,
            )

        points: List[ResourcePoint] = []
        interval = min(
            float(self.config.lifecycle_poll_interval_s),
            float(self.config.resource_sample_interval_s),
        )
        if interval <= 0:
            interval = requested_idle_s or 1.0

        # A1/A0 anchor at previous verified segment_checkpoint_pass without shifting;
        # A2 starts its D-second suspended-residence timer ONLY after suspended_confirmed.
        if is_explicit and suspended_confirmed_mono is not None:
            wait_anchor_mono = suspended_confirmed_mono
        else:
            wait_anchor_mono = prior_checkpoint_mono
        deadline = wait_anchor_mono + requested_idle_s

        # Passive observation only: no workload HTTP/status.
        points.append(self._sample_point(handle))
        self._observe_lifecycle(handle, "idle_start")

        if not is_zero_gap:
            while True:
                now = self.clock()
                remaining = deadline - now
                if remaining <= 1e-9:
                    break
                self.sleeper(min(interval, remaining))
                points.append(self._sample_point(handle))
                self._observe_lifecycle(handle, "idle_window")

        t_end, t_end_ns = self._capture_now()
        application_idle_s = duration_s(prior_checkpoint_ns, t_end_ns)
        suspended_residence_s = (
            duration_s(suspended_confirmed_ns, t_end_ns)
            if suspended_confirmed_ns is not None
            else None
        )
        measured = (
            suspended_residence_s
            if suspended_residence_s is not None
            else application_idle_s
        )
        scheduling_lateness_s = max(0.0, measured - requested_idle_s)
        integrals = summarize_window(points)
        self._event(
            "idle_end",
            t_mono=t_end,
            t_mono_ns=t_end_ns,
            gap_index=gap_index,
            requested_seconds=requested_idle_s,
            measured_seconds=measured,
            application_idle_s=application_idle_s,
            suspended_residence_s=suspended_residence_s,
            scheduling_lateness_s=scheduling_lateness_s,
            lc08_ms=lc08_ms,
            experiment_kind=self.config.experiment_kind,
            resource_integrals=integrals,
            raw_resource_samples=serialize_points(points),
            measurement_coverage=integrals.get("measurement_coverage"),
            t_wall_end=self.wall_clock(),
        )
        # Intentionally do NOT reconnect transport here.
        return {
            "gap_index": gap_index,
            "idle_end_mono": t_end,
            "idle_end_ns": t_end_ns,
            "prior_checkpoint_ns": prior_checkpoint_ns,
            "suspended_confirmed_ns": suspended_confirmed_ns,
        }

    def _post_idle_followup(
        self,
        handle: LogicalHandle,
        checkpoint_cycle: int,
        idle_info: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """First post-idle interaction: resume (A2) / transport wake + prior checkpoint verify."""
        gap_index = int(idle_info["gap_index"])
        return_op_id = f"{self.config.run_id}:gap_{gap_index}:return"
        prior_checkpoint_ns = int(idle_info["prior_checkpoint_ns"])
        suspended_confirmed_ns = idle_info.get("suspended_confirmed_ns")
        idle_end_ns = int(idle_info["idle_end_ns"])

        t_ret_req, t_ret_req_ns = self._capture_now()
        self._event(
            "return_request",
            t_mono=t_ret_req,
            t_mono_ns=t_ret_req_ns,
            operation_id=return_op_id,
            gap_index=gap_index,
            checkpoint_cycle=checkpoint_cycle,
            application_idle_s=duration_s(prior_checkpoint_ns, t_ret_req_ns),
            suspended_residence_s=(
                duration_s(int(suspended_confirmed_ns), t_ret_req_ns)
                if suspended_confirmed_ns is not None
                else None
            ),
        )

        outcome: Dict[str, Any] = {
            "return_op_id": return_op_id,
            "return_request_mono": t_ret_req,
            "return_request_ns": t_ret_req_ns,
            "idle_end_ns": idle_end_ns,
        }

        def _do() -> None:
            transport_timing: Dict[str, Any] = {}
            lc09_ms: Optional[float] = None
            ensure = getattr(self.adapter, "ensure_transport", None)

            if self.config.experiment_kind == EXPERIMENT_EXPLICIT_SUSPEND_RESUME:
                # LC09 starts at return_request before any recovery actions.
                self._event(
                    "resume_request",
                    t_mono=t_ret_req,
                    t_mono_ns=t_ret_req_ns,
                    operation_id=return_op_id,
                    gap_index=gap_index,
                )
                # 1) Resume sandbox FIRST (before ensure_transport).
                resume = getattr(self.adapter, "resume_sandbox", None)
                if callable(resume):
                    t_r0, t_r0_ns = self._capture_now()
                    detail = resume(handle) or {}
                    t_r1, t_r1_ns = self._capture_now()
                    self._event(
                        "sandbox_resumed",
                        t_mono=t_r1,
                        t_mono_ns=t_r1_ns,
                        operation_id=return_op_id,
                        gap_index=gap_index,
                        detail=detail,
                        duration_s=duration_s(t_r0_ns, t_r1_ns),
                    )
                # 2) Re-establish transport & confirm service-ready health.
                if callable(ensure):
                    t_e0, t_e0_ns = self._capture_now()
                    transport_timing = ensure(handle) or {}
                    t_e1, t_e1_ns = self._capture_now()
                    self._event(
                        "post_idle_transport",
                        t_mono=t_e1,
                        t_mono_ns=t_e1_ns,
                        operation_id=return_op_id,
                        gap_index=gap_index,
                        timing=transport_timing,
                        duration_s=duration_s(t_e0_ns, t_e1_ns),
                    )
                else:
                    h = self.adapter.health(handle)
                    if not _health_is_ready(h):
                        raise RuntimeError(
                            f"resumed_service_ready health check failed: {h}"
                        )
                t_res_ready, t_res_ready_ns = self._capture_now()
                lc09_ms = duration_ms(t_ret_req_ns, t_res_ready_ns)
                self._event(
                    "resumed_service_ready",
                    t_mono=t_res_ready,
                    t_mono_ns=t_res_ready_ns,
                    operation_id=return_op_id,
                    gap_index=gap_index,
                    lc09_ms=lc09_ms,
                )
            else:
                if callable(ensure):
                    t_e0, t_e0_ns = self._capture_now()
                    transport_timing = ensure(handle) or {}
                    t_e1, t_e1_ns = self._capture_now()
                    self._event(
                        "post_idle_transport",
                        t_mono=t_e1,
                        t_mono_ns=t_e1_ns,
                        operation_id=return_op_id,
                        gap_index=gap_index,
                        timing=transport_timing,
                        duration_s=duration_s(t_e0_ns, t_e1_ns),
                    )

            # First workload interaction after idle = prior checkpoint check.
            t_vb, t_vb_ns = self._capture_now()
            self._event(
                "verify_begin",
                t_mono=t_vb,
                t_mono_ns=t_vb_ns,
                operation_id=f"{return_op_id}:verify",
                parent_operation_id=return_op_id,
                purpose="return_prior_checkpoint",
                cycle=checkpoint_cycle,
            )
            self._verify_body(handle, checkpoint_cycle)
            t_vp, t_vp_ns = self._capture_now()
            lc04_ms = duration_ms(t_vb_ns, t_vp_ns)
            lc06_ms = duration_ms(t_ret_req_ns, t_vp_ns)
            self._event(
                "prior_checkpoint_pass",
                t_mono=t_vp,
                t_mono_ns=t_vp_ns,
                operation_id=return_op_id,
                gap_index=gap_index,
                checkpoint_cycle=checkpoint_cycle,
                lc04_ms=lc04_ms,
                lc06_ms=lc06_ms,
                lc09_ms=lc09_ms,
            )
            self._event(
                "post_idle_followup_total",
                t_mono=t_vp,
                t_mono_ns=t_vp_ns,
                operation_id=return_op_id,
                checkpoint_cycle=checkpoint_cycle,
                duration_s=duration_s(t_ret_req_ns, t_vp_ns),
                transport_timing=transport_timing,
            )
            self._event(
                "post_idle_checkpoint_verification_latency",
                t_mono=t_vp,
                t_mono_ns=t_vp_ns,
                operation_id=return_op_id,
                checkpoint_cycle=checkpoint_cycle,
                duration_s=duration_s(idle_end_ns, t_vp_ns),
                definition="idle end to completion of prior-checkpoint verification",
            )
            outcome["lc06_ms"] = lc06_ms
            outcome["lc09_ms"] = lc09_ms

        self._phase(
            f"post_idle_followup_before_cycle_{checkpoint_cycle + 1}",
            _do,
            operation_id=return_op_id,
            t_start=t_ret_req,
            t_start_ns=t_ret_req_ns,
        )
        return outcome

    def _workspace_and_health(
        self, handle: LogicalHandle
    ) -> tuple[Mapping[str, str], Dict[str, Any], Dict[str, Any]]:
        detailed = getattr(self.adapter, "read_workspace_detailed", None)
        path_status: Dict[str, Any] = {}
        if callable(detailed):
            detail = detailed(handle)
            fs = detail.get("files") or {}
            path_status = detail.get("path_status") or {}
            if detail.get("transport_ok") is False:
                raise RuntimeError(
                    f"transport_failure during workspace read: {detail.get('error') or path_status}"
                )
        else:
            fs = self.adapter.read_workspace(handle)

        health = self.adapter.health(handle)
        if health.get("failure_class") == "transport_failure":
            raise RuntimeError(f"transport_failure during verify health: {health}")
        return fs, health, path_status

    def _verify_body(self, handle: LogicalHandle, cycle: int) -> None:
        fs, health, path_status = self._workspace_and_health(handle)
        last = health.get("last_completed_step")
        in_sandbox: Optional[Dict[str, Any]] = None
        if self.config.in_sandbox_django_checks and cycle >= 2:
            run_is = getattr(self.adapter, "run_in_sandbox_django_validator", None)
            if callable(run_is):
                try:
                    in_sandbox = run_is(handle)
                except Exception as exc:  # noqa: BLE001
                    in_sandbox = {
                        "ok": False,
                        "failure_class": "verification_infra_error",
                        "error": str(exc),
                    }

        results = verifier.evaluate_checkpoint(
            cycle,
            fs,
            last_completed_step=last,
            path_status=path_status or None,
            in_sandbox_django=in_sandbox,
        )
        self._event(
            "verify",
            cycle=cycle,
            last_completed_step=last,
            workspace_files=sorted(fs.keys()),
            path_status=path_status,
            in_sandbox_django=in_sandbox,
            results=verifier.results_to_jsonable(results),
        )
        if not verifier.all_passed(results):
            failed = [r for r in results if not r.ok]
            raise AssertionError(f"checkpoint V after cycle {cycle} failed: {failed}")

    def _verify_segment(
        self,
        handle: LogicalHandle,
        cycle: int,
        *,
        seg_op_id: str,
        seg_req_ns: int,
    ) -> Tuple[float, int]:
        t_vb, t_vb_ns = self._capture_now()
        verify_op_id = f"{seg_op_id}:verify"
        self._event(
            "verify_begin",
            t_mono=t_vb,
            t_mono_ns=t_vb_ns,
            operation_id=verify_op_id,
            parent_operation_id=seg_op_id,
            purpose="post_segment",
            cycle=cycle,
        )
        _, t_vp, t_vp_ns = self._phase_timed(
            f"verify_cycle_{cycle}",
            lambda: self._verify_body(handle, cycle),
            operation_id=verify_op_id,
            parent_operation_id=seg_op_id,
            t_start=t_vb,
            t_start_ns=t_vb_ns,
        )
        self._event(
            "segment_checkpoint_pass",
            t_mono=t_vp,
            t_mono_ns=t_vp_ns,
            operation_id=seg_op_id,
            cycle=cycle,
            lc04_ms=duration_ms(t_vb_ns, t_vp_ns),
            lc05_ms=duration_ms(seg_req_ns, t_vp_ns),
        )
        return t_vp, t_vp_ns

    def _wait_job(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        deadline = self.clock() + self.config.replay_deadline_s
        while True:
            st = self.adapter.status(handle, job)
            status = st.get("status")
            if st.get("failure_class") == "transport_failure":
                self._event("replay_terminal", job_id=job.job_id, status="FAILED", raw=st)
                raise RuntimeError(f"transport_failure while polling replay: {st}")
            if status in {"COMPLETED", "FAILED"}:
                self._event("replay_terminal", job_id=job.job_id, status=status, raw=st)
                if status != "COMPLETED":
                    raise RuntimeError(f"replay job failed: {st}")
                if self.config.require_replay_exit_status:
                    if "exit_code" not in st or "completed_step" not in st:
                        raise RuntimeError(
                            "replay_exit_status_unavailable: expected exit_code and "
                            f"completed_step in terminal status: {st}"
                        )
                    try:
                        exit_code = int(st["exit_code"])
                        completed_step = int(st["completed_step"])
                    except (TypeError, ValueError) as exc:
                        raise RuntimeError(
                            f"replay_exit_status_invalid: terminal status: {st}"
                        ) from exc
                    if exit_code != 0 or completed_step != job.end_step:
                        raise RuntimeError(
                            "replay_command_failure: "
                            f"job={job.job_id} exit_code={exit_code} "
                            f"completed_step={completed_step} expected={job.end_step}"
                        )
                return st
            if self.clock() >= deadline:
                raise TimeoutError(f"replay deadline exceeded for {job.job_id}")
            self.sleeper(self.config.poll_interval_s)

    def run(self, acquire_config: Optional[Mapping[str, Any]] = None) -> List[Event]:
        handle: Optional[LogicalHandle] = None
        primary_error: Optional[BaseException] = None
        cfg_dict = dict(acquire_config or {})
        self._event(
            "run_begin",
            reference_mode=self.config.reference_mode,
            idle_seconds=(
                0.0
                if self.config.experiment_kind == EXPERIMENT_ZERO_GAP_CONTROL
                else self.config.idle_seconds
            ),
            experiment_kind=self.config.experiment_kind,
            platform=getattr(self.adapter, "name", "unknown"),
        )
        try:
            # 1) One-time platform preparation OUTSIDE acquire_request (LC01/LC02).
            prepare = getattr(self.adapter, "prepare", None)
            if callable(prepare):
                prep_op_id = f"{self.config.run_id}:prepare"
                prep_detail = self._phase(
                    "prepare",
                    lambda: prepare(dict(cfg_dict)),
                    operation_id=prep_op_id,
                )
                self._event(
                    "prepare_complete",
                    operation_id=prep_op_id,
                    detail=prep_detail if isinstance(prep_detail, Mapping) else {},
                )

            # 2) Acquisition: acquire_request -> service_ready (LC01) -> first_probe_pass (LC02).
            acq_op_id = f"{self.config.run_id}:acquire"
            t_acq_req, t_acq_req_ns = self._capture_now()
            self._event(
                "acquire_request",
                t_mono=t_acq_req,
                t_mono_ns=t_acq_req_ns,
                operation_id=acq_op_id,
            )

            def _acquire_to_service_ready() -> Tuple[LogicalHandle, Any]:
                h = self.adapter.acquire(dict(cfg_dict))
                health_payload = h.meta.get("health")
                if not _health_is_ready(health_payload):
                    health_payload = self.adapter.health(h)
                    if not _health_is_ready(health_payload):
                        raise RuntimeError(
                            f"service_ready health check failed: {health_payload}"
                        )
                    h.meta["health"] = health_payload
                return h, health_payload

            (handle, health_payload), t_ready, t_ready_ns = self._phase_timed(
                "acquire",
                _acquire_to_service_ready,
                operation_id=acq_op_id,
                t_start=t_acq_req,
                t_start_ns=t_acq_req_ns,
            )
            self._event(
                "service_ready",
                t_mono=t_ready,
                t_mono_ns=t_ready_ns,
                operation_id=acq_op_id,
                identity=handle.identity,
                lc01_ms=duration_ms(t_acq_req_ns, t_ready_ns),
                health=health_payload,
            )
            self._event(
                "acquire",
                t_mono=t_ready,
                t_mono_ns=t_ready_ns,
                operation_id=acq_op_id,
                identity=handle.identity,
                platform=handle.platform,
                meta={
                    k: handle.meta.get(k)
                    for k in (
                        "image",
                        "digest_label",
                        "transport",
                        "readiness_probe_enabled",
                        "platform_versions",
                        "resource_limits",
                        "native_idle_policy",
                        "effective_container_command",
                        "uses_image_entrypoint",
                        "resource_accounting_boundary",
                    )
                    if k in handle.meta
                },
            )

            probe_fn = getattr(self.adapter, "probe_first_command", None)
            if callable(probe_fn):
                nonce = f"probe-{self.config.run_id}-{uuid.uuid4().hex[:8]}"
                probe = probe_fn(handle, nonce) or {}
                ok = (
                    probe.get("ok") is True
                    and probe.get("stdout") == nonce
                    and int(probe.get("exit_code", -1)) == 0
                )
                t_probe, t_probe_ns = self._capture_now()
                if not ok:
                    self._event(
                        "first_probe_fail",
                        t_mono=t_probe,
                        t_mono_ns=t_probe_ns,
                        operation_id=acq_op_id,
                        nonce=nonce,
                        probe=probe,
                    )
                    raise RuntimeError(f"first_command_probe_failed: {probe}")
                self._event(
                    "first_probe_pass",
                    t_mono=t_probe,
                    t_mono_ns=t_probe_ns,
                    operation_id=acq_op_id,
                    nonce=nonce,
                    probe=probe,
                    lc01_ms=duration_ms(t_acq_req_ns, t_ready_ns),
                    lc02_ms=duration_ms(t_acq_req_ns, t_probe_ns),
                )
            else:
                self._event(
                    "first_probe_skipped",
                    operation_id=acq_op_id,
                    reason="adapter_has_no_probe_first_command",
                )

            # 3) Diagnostic checks strictly OUTSIDE LC02 and LC05.
            expected_trace = str(cfg_dict.get("trace_sha256") or "").strip()
            if expected_trace:
                verify_trace = getattr(self.adapter, "verify_trace_sha256", None)
                if not callable(verify_trace):
                    raise RuntimeError(
                        "trace_sha256 configured but adapter lacks verify_trace_sha256"
                    )
                evidence = verify_trace(handle, expected_trace)
                self._event("trace_sha256_verify", **dict(evidence))
                if not evidence.get("ok"):
                    raise RuntimeError(
                        f"trace_sha256 verification failed: {evidence}"
                    )
            self._sample(handle, "post_acquire")
            self._observe_lifecycle(handle, "post_acquire")

            last_checkpoint_mono: float = t_ready
            last_checkpoint_ns: int = t_ready_ns

            # 4) Execution segments & inter-segment idle/return windows.
            for i, (start, end) in enumerate(CYCLES):
                cycle = i + 1
                return_info: Optional[Dict[str, Any]] = None
                if i > 0 and not self.config.reference_mode:
                    idle_info = self._idle(
                        handle,
                        gap_index=i,
                        prior_checkpoint_mono=last_checkpoint_mono,
                        prior_checkpoint_ns=last_checkpoint_ns,
                    )
                    return_info = self._post_idle_followup(
                        handle, cycle - 1, idle_info
                    )

                seg_op_id = f"{self.config.run_id}:segment_{cycle}"
                t_seg_req, t_seg_req_ns = self._capture_now()
                self._event(
                    "segment_request",
                    t_mono=t_seg_req,
                    t_mono_ns=t_seg_req_ns,
                    operation_id=seg_op_id,
                    cycle=cycle,
                    start_step=start,
                    end_step=end,
                )

                def _replay(
                    s: int = start,
                    e: int = end,
                    c: int = cycle,
                    op_id: str = seg_op_id,
                ) -> Tuple[JobHandle, Dict[str, Any]]:
                    ensure = getattr(self.adapter, "ensure_transport", None)
                    if callable(ensure):
                        ensure(handle)
                    job = self.adapter.execute_range(handle, s, e)
                    self._event(
                        "replay_submit",
                        operation_id=op_id,
                        start=s,
                        end=e,
                        job_id=job.job_id,
                        cycle=c,
                    )
                    st = self._wait_job(handle, job)
                    return job, st

                (job, st), t_term, t_term_ns = self._phase_timed(
                    f"replay_cycle_{cycle}",
                    _replay,
                    operation_id=seg_op_id,
                    t_start=t_seg_req,
                    t_start_ns=t_seg_req_ns,
                )
                self._event(
                    "terminal_validated",
                    t_mono=t_term,
                    t_mono_ns=t_term_ns,
                    operation_id=seg_op_id,
                    cycle=cycle,
                    job_id=job.job_id,
                    lc03_ms=duration_ms(t_seg_req_ns, t_term_ns),
                    server_exec_ms=st.get("server_exec_ms"),
                )
                if cycle == 1:
                    self._event(
                        "common_first_exec_latency",
                        t_mono=t_term,
                        t_mono_ns=t_term_ns,
                        operation_id=seg_op_id,
                        duration_s=duration_s(t_seg_req_ns, t_term_ns),
                        definition="first replay segment request to terminal validation (excludes pre-segment diagnostics)",
                    )
                if return_info is not None:
                    self._event(
                        "post_idle_to_next_replay_completion",
                        t_mono=t_term,
                        t_mono_ns=t_term_ns,
                        operation_id=return_info["return_op_id"],
                        checkpoint_cycle=cycle - 1,
                        next_cycle=cycle,
                        duration_s=duration_s(int(return_info["idle_end_ns"]), t_term_ns),
                        definition="idle end to next replay terminal; includes checkpoint verification",
                    )

                last_checkpoint_mono, last_checkpoint_ns = self._verify_segment(
                    handle,
                    cycle,
                    seg_op_id=seg_op_id,
                    seg_req_ns=t_seg_req_ns,
                )
                if return_info is not None:
                    ret_req_ns = int(return_info["return_request_ns"])
                    self._event(
                        "next_checkpoint_pass",
                        t_mono=last_checkpoint_mono,
                        t_mono_ns=last_checkpoint_ns,
                        operation_id=return_info["return_op_id"],
                        checkpoint_cycle=cycle - 1,
                        next_cycle=cycle,
                        lc07_ms=duration_ms(ret_req_ns, last_checkpoint_ns),
                    )
                self._sample(handle, f"post_cycle_{cycle}")

            # Workload correctness is established before cleanup; process exit
            # success still requires logical deletion evidence afterwards.
            self._event("workload_success")
            return self.events
        except Exception as exc:  # noqa: BLE001
            primary_error = exc
            self._event("run_failure", error=str(exc))
            raise
        finally:
            if handle is not None:
                cleanup_error: Optional[BaseException] = None
                reclaim: Any = None
                rel_op_id = f"{self.config.run_id}:release"
                t_rel_req, t_rel_req_ns = self._capture_now()
                self._event(
                    "release_request",
                    t_mono=t_rel_req,
                    t_mono_ns=t_rel_req_ns,
                    operation_id=rel_op_id,
                    identity=handle.identity,
                )
                try:
                    def _release() -> Any:
                        release = getattr(self.adapter, "release_with_reclaim", None)
                        if callable(release):
                            res = release(handle)
                        else:
                            self.adapter.release(handle)
                            res = {
                                "logical_deleted": True,
                                "physically_reclaimed": None,
                                "unavailable_reason": "adapter_has_no_release_with_reclaim",
                            }
                        t_done, t_done_ns = self._capture_now()
                        if isinstance(res, Mapping):
                            milestones: List[Tuple[int, str, Dict[str, Any]]] = []
                            if res.get("logical_deleted") is True:
                                cand_ns = res.get("logical_deleted_t_mono_ns")
                                if (
                                    isinstance(cand_ns, int)
                                    and not isinstance(cand_ns, bool)
                                    and t_rel_req_ns <= cand_ns <= t_done_ns
                                ):
                                    log_ns = cand_ns
                                else:
                                    log_ns = t_done_ns
                                milestones.append(
                                    (
                                        log_ns,
                                        "logical_deleted",
                                        {
                                            "identity": handle.identity,
                                            "lc10_ms": duration_ms(t_rel_req_ns, log_ns),
                                        },
                                    )
                                )
                            if res.get("physically_reclaimed") is True:
                                cand_ns = res.get("reclaim_confirmed_t_mono_ns")
                                if (
                                    isinstance(cand_ns, int)
                                    and not isinstance(cand_ns, bool)
                                    and t_rel_req_ns <= cand_ns <= t_done_ns
                                ):
                                    rec_ns = cand_ns
                                else:
                                    rec_ns = t_done_ns
                                milestones.append(
                                    (
                                        rec_ns,
                                        "reclaim_confirmed",
                                        {
                                            "identity": handle.identity,
                                            "lc11_ms": duration_ms(t_rel_req_ns, rec_ns),
                                        },
                                    )
                                )
                            # Emit in chronological order so monotonic recorder stays valid
                            # regardless of whether logical or physical finishes first.
                            milestones.sort(key=lambda item: item[0])
                            for m_ns, m_name, m_payload in milestones:
                                self._event(
                                    m_name,
                                    t_mono=m_ns / _NS_PER_SECOND,
                                    t_mono_ns=m_ns,
                                    operation_id=rel_op_id,
                                    **m_payload,
                                )
                        return res

                    reclaim = self._phase(
                        "cleanup",
                        _release,
                        operation_id=rel_op_id,
                        t_start=t_rel_req,
                        t_start_ns=t_rel_req_ns,
                    )
                    self._event(
                        "release",
                        operation_id=rel_op_id,
                        identity=handle.identity,
                        reclaim=reclaim,
                    )
                except Exception as exc:  # noqa: BLE001
                    cleanup_error = exc
                    self._event("release_error", operation_id=rel_op_id, error=str(exc))
                if cleanup_error is not None:
                    if primary_error is not None:
                        # Preserve the primary failure; attach cleanup as event only.
                        self._event(
                            "cleanup_error_suppressed_after_primary_failure",
                            primary=str(primary_error),
                            cleanup=str(cleanup_error),
                        )
                    else:
                        raise cleanup_error
                elif primary_error is None and isinstance(reclaim, Mapping):
                    logical = reclaim.get("logical_deleted")
                    physical = reclaim.get("physically_reclaimed")
                    if logical is not True:
                        raise RuntimeError(
                            "cleanup_logical_delete_failed: "
                            f"logical_deleted={logical!r} reclaim={reclaim}"
                        )
                    self._event(
                        "run_success",
                        reclaim={
                            "logical_deleted": logical,
                            "physically_reclaimed": physical,
                            "unavailable_reason": reclaim.get("unavailable_reason"),
                        },
                    )
