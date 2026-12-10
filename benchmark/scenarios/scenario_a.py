"""Scenario A orchestration (reference, native-idle, explicit suspend/resume).

Native-idle policy experiments pause client transports during idle gaps but do
NOT re-establish them before the first post-idle interaction. Follow-up latency
therefore includes proxy establishment, health, and any wake-up overhead.

Explicit suspend/resume is a separate mechanism experiment gated by
experiment_kind="explicit_suspend_resume".
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from benchmark.adapters.base import JobHandle, LogicalHandle, PlatformAdapter
from benchmark.metrics.recorder import EventRecorder
from benchmark.metrics.resources import (
    ResourcePoint,
    serialize_points,
    summarize_window,
)
from benchmark.verifiers import django_11099 as verifier


CYCLES: Sequence[tuple[int, int]] = ((1, 4), (5, 8), (9, 12), (13, 15))

EXPERIMENT_NATIVE_IDLE = "native_idle"
EXPERIMENT_EXPLICIT_SUSPEND_RESUME = "explicit_suspend_resume"


@dataclass
class ScenarioAConfig:
    idle_seconds: float = 243.0
    reference_mode: bool = True  # True => zero extra idle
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

    def _event(self, name: str, **payload: Any) -> None:
        payload = {
            "run_id": self.config.run_id,
            "digest_label": self.config.digest_label,
            **payload,
        }
        event = Event(name=name, t_mono=self.clock(), payload=payload)
        self.events.append(event)
        if self.recorder is not None:
            self.recorder.emit(name, **payload)

    def _phase(self, name: str, fn: Callable[[], Any]) -> Any:
        t0_mono = self.clock()
        t0_wall = self.wall_clock()
        self._event(f"{name}_begin", t_wall=t0_wall)
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001
            self._event(
                f"{name}_end",
                ok=False,
                error=str(exc),
                duration_s=self.clock() - t0_mono,
                t_wall_end=self.wall_clock(),
            )
            raise
        self._event(
            f"{name}_end",
            ok=True,
            duration_s=self.clock() - t0_mono,
            t_wall_end=self.wall_clock(),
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
        t = self.clock()
        if not callable(sample):
            return ResourcePoint(t_mono=t, unavailable_reason="adapter_has_no_sample_resources")
        try:
            raw = sample(handle) or {}
        except Exception as exc:  # noqa: BLE001
            return ResourcePoint(
                t_mono=t,
                unavailable_reason=f"sample_exception:{exc}",
            )
        reason = str(raw.get("unavailable_reason") or "")
        cpu = raw.get("cpu_usage_seconds")
        mem = raw.get("memory_bytes")
        identity = str(
            raw.get("cgroup_identity")
            or (
                f"{raw.get('uid') or ''}:{raw.get('cgroup_path') or ''}"
                if (raw.get("uid") or raw.get("cgroup_path"))
                else ""
            )
        )
        return ResourcePoint(
            t_mono=t,
            cpu_usage_seconds=float(cpu) if cpu is not None else None,
            memory_bytes=float(mem) if mem is not None else None,
            source=str(raw.get("source") or ""),
            unavailable_reason=reason,
            cgroup_identity=identity,
            raw=dict(raw),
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
        self._event("resource_sample", where=where, sample=sample)

    def _idle(self, handle: LogicalHandle) -> float:
        """Native-idle: pause transport only. No resume / warm-up before return."""
        pause = getattr(self.adapter, "pause_transport", None)
        suspend = getattr(self.adapter, "suspend_sandbox", None)

        t0 = self.clock()
        self._event(
            "idle_begin",
            seconds=self.config.idle_seconds,
            experiment_kind=self.config.experiment_kind,
            t_wall=self.wall_clock(),
        )
        if callable(pause):
            pause()
            self._event("transport_paused")

        if self.config.experiment_kind == EXPERIMENT_EXPLICIT_SUSPEND_RESUME and callable(suspend):
            try:
                detail = suspend(handle)
                self._event("sandbox_suspended", detail=detail or {})
            except Exception as exc:  # noqa: BLE001
                self._event("sandbox_suspend_error", error=str(exc))
                raise

        points: List[ResourcePoint] = []
        interval = min(
            float(self.config.lifecycle_poll_interval_s),
            float(self.config.resource_sample_interval_s),
        )
        if interval <= 0:
            interval = float(self.config.idle_seconds) or 1.0

        # Passive observation only: no workload HTTP/status.
        # Target a monotonic deadline so observation work does not stretch the gap.
        deadline = t0 + float(self.config.idle_seconds)
        points.append(self._sample_point(handle))
        self._observe_lifecycle(handle, "idle_start")

        while True:
            now = self.clock()
            remaining = deadline - now
            if remaining <= 1e-9:
                break
            self.sleeper(min(interval, remaining))
            points.append(self._sample_point(handle))
            self._observe_lifecycle(handle, "idle_window")

        measured = self.clock() - t0
        integrals = summarize_window(points)
        self._event(
            "idle_end",
            requested_seconds=self.config.idle_seconds,
            measured_seconds=measured,
            experiment_kind=self.config.experiment_kind,
            resource_integrals=integrals,
            raw_resource_samples=serialize_points(points),
            measurement_coverage=integrals.get("measurement_coverage"),
            t_wall_end=self.wall_clock(),
        )
        # Intentionally do NOT resume_transport here.
        return self.clock()

    def _post_idle_followup(
        self,
        handle: LogicalHandle,
        checkpoint_cycle: int,
        idle_end_at: Optional[float] = None,
    ) -> None:
        """First post-idle interaction: transport wake + prior checkpoint verify."""

        def _do() -> None:
            t0 = self.clock()
            transport_timing: Dict[str, Any] = {}
            ensure = getattr(self.adapter, "ensure_transport", None)
            if callable(ensure):
                transport_timing = ensure(handle) or {}
                self._event(
                    "post_idle_transport",
                    timing=transport_timing,
                    duration_s=self.clock() - t0,
                )

            if self.config.experiment_kind == EXPERIMENT_EXPLICIT_SUSPEND_RESUME:
                resume = getattr(self.adapter, "resume_sandbox", None)
                if callable(resume):
                    t_resume = self.clock()
                    detail = resume(handle) or {}
                    self._event(
                        "sandbox_resumed",
                        detail=detail,
                        duration_s=self.clock() - t_resume,
                    )
                    # Transport may need another ensure after sandbox wake.
                    if callable(ensure):
                        t_e2 = self.clock()
                        timing2 = ensure(handle) or {}
                        self._event(
                            "post_resume_transport",
                            timing=timing2,
                            duration_s=self.clock() - t_e2,
                        )

            # First workload interaction after idle = prior checkpoint check.
            self._verify_body(handle, checkpoint_cycle)
            verified_at = self.clock()
            self._event(
                "post_idle_followup_total",
                checkpoint_cycle=checkpoint_cycle,
                duration_s=verified_at - t0,
                transport_timing=transport_timing,
            )
            if idle_end_at is not None:
                self._event(
                    "post_idle_checkpoint_verification_latency",
                    checkpoint_cycle=checkpoint_cycle,
                    duration_s=verified_at - idle_end_at,
                    definition="idle end to completion of prior-checkpoint verification",
                )

        self._phase(f"post_idle_followup_before_cycle_{checkpoint_cycle + 1}", _do)

    def _workspace_and_health(self, handle: LogicalHandle) -> tuple[Mapping[str, str], Dict[str, Any], Dict[str, Any]]:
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

    def _verify(self, handle: LogicalHandle, cycle: int) -> None:
        self._phase(f"verify_cycle_{cycle}", lambda: self._verify_body(handle, cycle))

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
        self._event(
            "run_begin",
            reference_mode=self.config.reference_mode,
            idle_seconds=self.config.idle_seconds,
            experiment_kind=self.config.experiment_kind,
            platform=getattr(self.adapter, "name", "unknown"),
        )
        try:
            def _acquire() -> LogicalHandle:
                return self.adapter.acquire(dict(acquire_config or {}))

            handle = self._phase("acquire", _acquire)
            acquired_at = self.clock()
            self._event(
                "acquire",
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
            expected_trace = str((acquire_config or {}).get("trace_sha256") or "").strip()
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

            for i, (start, end) in enumerate(CYCLES):
                cycle = i + 1
                idle_end_at: Optional[float] = None
                if i > 0 and not self.config.reference_mode:
                    idle_end_at = self._idle(handle)
                    self._post_idle_followup(handle, cycle - 1, idle_end_at)
                    self._sample(handle, f"post_idle_before_cycle_{cycle}")

                def _replay(s: int = start, e: int = end, c: int = cycle) -> Dict[str, Any]:
                    # Ensure transport for submit without counting as post-idle warm-up
                    # when not coming from idle (reference or mid-session).
                    ensure = getattr(self.adapter, "ensure_transport", None)
                    if callable(ensure):
                        ensure(handle)
                    job = self.adapter.execute_range(handle, s, e)
                    self._event("replay_submit", start=s, end=e, job_id=job.job_id, cycle=c)
                    return self._wait_job(handle, job)

                self._phase(f"replay_cycle_{cycle}", _replay)
                if cycle == 1:
                    self._event(
                        "common_first_exec_latency",
                        duration_s=self.clock() - acquired_at,
                        definition="acquire completion to first replay terminal",
                    )
                if idle_end_at is not None:
                    self._event(
                        "post_idle_to_next_replay_completion",
                        checkpoint_cycle=cycle - 1,
                        next_cycle=cycle,
                        duration_s=self.clock() - idle_end_at,
                        definition="idle end to next replay terminal; includes checkpoint verification",
                    )
                self._verify(handle, cycle)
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
                try:
                    def _release() -> Any:
                        release = getattr(self.adapter, "release_with_reclaim", None)
                        if callable(release):
                            return release(handle)
                        self.adapter.release(handle)
                        return {
                            "logical_deleted": True,
                            "physically_reclaimed": None,
                            "unavailable_reason": "adapter_has_no_release_with_reclaim",
                        }

                    reclaim = self._phase("cleanup", _release)
                    self._event("release", identity=handle.identity, reclaim=reclaim)
                except Exception as exc:  # noqa: BLE001
                    cleanup_error = exc
                    self._event("release_error", error=str(exc))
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
