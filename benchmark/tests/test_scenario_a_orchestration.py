"""Unit tests for Scenario A driver orchestration (fake adapter/clock)."""

from __future__ import annotations

import unittest
from typing import Any, Dict, List, Mapping

from benchmark.adapters.base import JobHandle, LogicalHandle
from benchmark.scenarios.scenario_a import CYCLES, ScenarioAConfig, ScenarioADriver
from benchmark.tests.test_django_11099_verifier import NEW, OLD


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class FakeAdapter:
    name = "fake"

    def __init__(self) -> None:
        self.released = False
        self.workspace: Dict[str, str] = {
            "edit_file.py": "x",
            "django/contrib/auth/validators.py": f"{OLD}\n",
        }
        self.last_completed_step = 0
        self.status_polls_during_idle = 0
        self._in_idle = False
        self.submitted: List[tuple[int, int]] = []

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        return LogicalHandle(platform=self.name, identity="fake-1", meta=dict(config))

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        self.submitted.append((start_step, end_step))
        # Apply filesystem effects approximating the real trace boundaries.
        if end_step >= 4 and self.last_completed_step < 4:
            self.workspace["edit_file.py"] = "x"
            self.workspace["django/contrib/auth/validators.py"] = f"{OLD}\n"
        if end_step >= 8:
            self.workspace["reproduce_issue.py"] = "y"
            self.workspace["django/contrib/auth/validators.py"] = f"{NEW}\n"
        if end_step >= 12:
            self.workspace["reproduce_issue.py"] = "y2"
        if end_step >= 15:
            self.workspace.pop("edit_file.py", None)
            self.workspace.pop("reproduce_issue.py", None)
        self.last_completed_step = end_step
        return JobHandle(job_id=f"job-{start_step}-{end_step}", start_step=start_step, end_step=end_step)

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        if self._in_idle:
            self.status_polls_during_idle += 1
        return {"status": "COMPLETED", "job_id": job.job_id}

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        return {"status": "UP", "last_completed_step": self.last_completed_step, "total_steps": 15}

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        return dict(self.workspace)

    def release(self, handle: LogicalHandle) -> None:
        self.released = True


class OrchestrationTests(unittest.TestCase):
    def test_cycle_ranges(self):
        self.assertEqual(list(CYCLES), [(1, 4), (5, 8), (9, 12), (13, 15)])

    def test_reference_mode_four_verifies_no_idle(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True, idle_seconds=243),
            clock=clock,
            sleeper=clock.sleep,
        )
        events = driver.run()
        names = [e.name for e in events]
        self.assertEqual(names.count("verify"), 4)
        self.assertEqual(names.count("idle_begin"), 0)
        self.assertEqual(adapter.submitted, [(1, 4), (5, 8), (9, 12), (13, 15)])
        self.assertTrue(adapter.released)

    def test_idle_mode_three_idles_and_seven_verifies(self):
        clock = FakeClock()
        adapter = FakeAdapter()

        def sleeper(seconds: float) -> None:
            # Mark idle window for poll detection.
            if seconds >= 1:
                adapter._in_idle = True
            clock.sleep(seconds)
            adapter._in_idle = False

        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=False, idle_seconds=243, poll_interval_s=0.01),
            clock=clock,
            sleeper=sleeper,
        )
        events = driver.run()
        names = [e.name for e in events]
        self.assertEqual(names.count("idle_begin"), 3)
        self.assertEqual(names.count("verify"), 7)  # 3 post-idle + 4 post-replay
        self.assertEqual(adapter.status_polls_during_idle, 0)
        self.assertAlmostEqual(clock.t, 243 * 3, places=3)
        self.assertTrue(adapter.released)

    def test_release_on_verify_failure(self):
        clock = FakeClock()
        adapter = FakeAdapter()

        def boom_read(handle: LogicalHandle) -> Mapping[str, str]:
            # Force C1 failure: missing validators
            return {"edit_file.py": "x"}

        adapter.read_workspace = boom_read  # type: ignore[method-assign]
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        with self.assertRaises(AssertionError):
            driver.run()
        self.assertTrue(adapter.released)


if __name__ == "__main__":
    unittest.main()
