"""Scenario A orchestration (continuous reference and idle modes).

Does not talk to a live cluster by itself. Adapters supply acquire/replay/verify I/O.
"""

from __future__ import annotations

import time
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
    poll_interval_s: float = 0.05
    disable_internal_sleep: bool = True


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
    ) -> None:
        self.adapter = adapter
        self.config = config
        self.clock = clock
        self.sleeper = sleeper
        self.recorder = recorder
        self.events: List[Event] = []

    def _event(self, name: str, **payload: Any) -> None:
        event = Event(name=name, t_mono=self.clock(), payload=payload)
        self.events.append(event)
        if self.recorder is not None:
            self.recorder.emit(name, **payload)

    def _idle(self) -> None:
        # No workload interaction during idle (no status polls).
        self._event("idle_begin", seconds=self.config.idle_seconds)
        self.sleeper(self.config.idle_seconds)
        self._event("idle_end")

    def _verify(self, handle: LogicalHandle, cycle: int) -> None:
        fs = self.adapter.read_workspace(handle)
        health = self.adapter.health(handle)
        last = health.get("last_completed_step")
        results = verifier.evaluate_checkpoint(cycle, fs, last_completed_step=last)
        self._event(
            "verify",
            cycle=cycle,
            results=verifier.results_to_jsonable(results),
        )
        if not verifier.all_passed(results):
            failed = [r for r in results if not r.ok]
            raise AssertionError(f"checkpoint V after cycle {cycle} failed: {failed}")

    def _wait_job(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        deadline = self.clock() + self.config.replay_deadline_s
        while True:
            st = self.adapter.status(handle, job)
            status = st.get("status")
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
        try:
            handle = self.adapter.acquire(dict(acquire_config or {}))
            self._event("acquire", identity=handle.identity, platform=handle.platform)
            for i, (start, end) in enumerate(CYCLES):
                cycle = i + 1
                if i > 0:
                    if not self.config.reference_mode:
                        self._idle()
                        # First request after idle is the prior checkpoint check.
                        self._verify(handle, cycle - 1)
                    # reference_mode: no extra idle; still verify after each cycle only
                job = self.adapter.execute_range(handle, start, end)
                self._event("replay_submit", start=start, end=end, job_id=job.job_id)
                self._wait_job(handle, job)
                self._verify(handle, cycle)
            return self.events
        finally:
            if handle is not None:
                try:
                    self.adapter.release(handle)
                    self._event("release", identity=handle.identity)
                except Exception as exc:  # noqa: BLE001 — record cleanup failure
                    self._event("release_error", error=str(exc))
                    raise
