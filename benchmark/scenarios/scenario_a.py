"""Scenario A orchestration (continuous reference and idle modes).

Does not talk to a live cluster by itself. Adapters supply acquire/replay/verify I/O.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from benchmark.adapters.base import JobHandle, LogicalHandle, PlatformAdapter
from benchmark.metrics.recorder import EventRecorder
from benchmark.verifiers import django_11099 as verifier


CYCLES: Sequence[tuple[int, int]] = ((1, 4), (5, 8), (9, 12), (13, 15))


@dataclass
class ScenarioAConfig:
    idle_seconds: float = 243.0
    reference_mode: bool = True  # True => zero extra idle
    replay_deadline_s: float = 3600.0
    poll_interval_s: float = 0.5
    disable_internal_sleep: bool = True
    digest_label: str = "not_digest_verified_path_c_regen"
    run_id: str = ""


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

    def _idle(self) -> None:
        # No workload interaction during idle (no status polls).
        # Drop client transports so port-forward/proxy keepalives do not warm the path.
        pause = getattr(self.adapter, "pause_transport", None)
        resume = getattr(self.adapter, "resume_transport", None)
        measured_start = self.wall_clock()
        self._event("idle_begin", seconds=self.config.idle_seconds, t_wall=measured_start)
        if callable(pause):
            pause()
            self._event("transport_paused")
        self.sleeper(self.config.idle_seconds)
        measured_end = self.wall_clock()
        if callable(resume):
            resume()
            self._event("transport_resumed")
        self._event(
            "idle_end",
            requested_seconds=self.config.idle_seconds,
            measured_seconds=measured_end - measured_start,
            t_wall_end=measured_end,
        )

    def _sample(self, handle: LogicalHandle, where: str) -> None:
        sample = getattr(self.adapter, "sample_resources", None)
        if callable(sample):
            try:
                self._event("resource_sample", where=where, sample=sample(handle))
            except Exception as exc:  # noqa: BLE001
                self._event(
                    "resource_sample",
                    where=where,
                    failure_class="transport_failure",
                    error=str(exc),
                )

    def _verify(self, handle: LogicalHandle, cycle: int) -> None:
        def _do() -> None:
            fs = self.adapter.read_workspace(handle)
            health = self.adapter.health(handle)
            if health.get("failure_class") == "transport_failure":
                raise RuntimeError(f"transport_failure during verify health: {health}")
            last = health.get("last_completed_step")
            results = verifier.evaluate_checkpoint(cycle, fs, last_completed_step=last)
            self._event(
                "verify",
                cycle=cycle,
                last_completed_step=last,
                workspace_files=sorted(fs.keys()),
                results=verifier.results_to_jsonable(results),
            )
            if not verifier.all_passed(results):
                failed = [r for r in results if not r.ok]
                raise AssertionError(f"checkpoint V after cycle {cycle} failed: {failed}")

        self._phase(f"verify_cycle_{cycle}", _do)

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
                return st
            if self.clock() >= deadline:
                raise TimeoutError(f"replay deadline exceeded for {job.job_id}")
            self.sleeper(self.config.poll_interval_s)

    def run(self, acquire_config: Optional[Mapping[str, Any]] = None) -> List[Event]:
        handle: Optional[LogicalHandle] = None
        self._event(
            "run_begin",
            reference_mode=self.config.reference_mode,
            idle_seconds=self.config.idle_seconds,
            platform=getattr(self.adapter, "name", "unknown"),
        )
        try:
            def _acquire() -> LogicalHandle:
                return self.adapter.acquire(dict(acquire_config or {}))

            handle = self._phase("acquire", _acquire)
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
                    )
                    if k in handle.meta
                },
            )
            self._sample(handle, "post_acquire")

            for i, (start, end) in enumerate(CYCLES):
                cycle = i + 1
                if i > 0:
                    if not self.config.reference_mode:
                        self._idle()
                        # First request after idle is the prior checkpoint check.
                        self._verify(handle, cycle - 1)
                        self._sample(handle, f"post_idle_before_cycle_{cycle}")
                def _replay(s: int = start, e: int = end) -> Dict[str, Any]:
                    job = self.adapter.execute_range(handle, s, e)
                    self._event("replay_submit", start=s, end=e, job_id=job.job_id, cycle=cycle)
                    return self._wait_job(handle, job)

                self._phase(f"replay_cycle_{cycle}", _replay)
                self._verify(handle, cycle)
                self._sample(handle, f"post_cycle_{cycle}")
            self._event("run_success")
            return self.events
        except Exception as exc:  # noqa: BLE001
            self._event("run_failure", error=str(exc))
            raise
        finally:
            if handle is not None:
                try:
                    def _release() -> None:
                        self.adapter.release(handle)

                    self._phase("cleanup", _release)
                    self._event("release", identity=handle.identity)
                except Exception as exc:  # noqa: BLE001 — record cleanup failure
                    self._event("release_error", error=str(exc))
                    raise
