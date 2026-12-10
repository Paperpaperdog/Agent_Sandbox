"""Unit tests for Scenario A driver orchestration (fake adapter/clock)."""

from __future__ import annotations

import unittest
from typing import Any, Dict, List, Mapping, Optional

from benchmark.adapters.base import JobHandle, LogicalHandle
from benchmark.scenarios.scenario_a import (
    EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
    CYCLES,
    ScenarioAConfig,
    ScenarioADriver,
)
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
        self.reclaim_called = False
        self.workspace: Dict[str, str] = {
            "edit_file.py": "x",
            "django/contrib/auth/validators.py": f"{OLD}\n",
        }
        self.last_completed_step = 0
        self.status_polls_during_idle = 0
        self._in_idle = False
        self.submitted: List[tuple[int, int]] = []
        self.transport_up = True
        self.pause_calls = 0
        self.ensure_calls = 0
        self.resume_transport_calls = 0
        self.suspend_calls = 0
        self.resume_sandbox_calls = 0
        self.lifecycle_snapshots = 0

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        return LogicalHandle(platform=self.name, identity="fake-1", meta=dict(config))

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        self.submitted.append((start_step, end_step))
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
        return {
            "status": "COMPLETED",
            "job_id": job.job_id,
            "exit_code": 0,
            "completed_step": job.end_step,
        }

    def verify_trace_sha256(self, handle: LogicalHandle, expected: str) -> Dict[str, Any]:
        return {
            "ok": True,
            "actual": expected,
            "expected": expected,
            "failure_class": "",
        }

    def health(self, handle: LogicalHandle) -> Dict[str, Any]:
        if not self.transport_up:
            return {"status": "DOWN", "failure_class": "transport_failure", "error": "down"}
        return {"status": "UP", "last_completed_step": self.last_completed_step, "total_steps": 15}

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        return dict(self.workspace)

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        files = dict(self.workspace)
        status = {
            "edit_file.py": "present" if "edit_file.py" in files else "missing",
            "reproduce_issue.py": "present" if "reproduce_issue.py" in files else "missing",
            "django/contrib/auth/validators.py": (
                "present" if "django/contrib/auth/validators.py" in files else "missing"
            ),
        }
        return {"files": files, "path_status": status, "transport_ok": True, "error": ""}

    def pause_transport(self) -> None:
        self.pause_calls += 1
        self.transport_up = False

    def resume_transport(self) -> None:
        # Must not be called by native-idle driver path.
        self.resume_transport_calls += 1
        self.transport_up = True

    def ensure_transport(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.ensure_calls += 1
        was_down = not self.transport_up
        self.transport_up = True
        return {
            "already_up": not was_down,
            "proxy_establish_s": 1.5 if was_down else 0.0,
            "health_s": 0.25 if was_down else 0.01,
        }

    def suspend_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.suspend_calls += 1
        return {"state": "SUSPENDED"}

    def resume_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.resume_sandbox_calls += 1
        return {"state": "RUNNING", "duration_s": 0.4}

    def observe_lifecycle(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.lifecycle_snapshots += 1
        return {"exists": True, "phase": "Running" if self.transport_up else "Running", "uid": "u1"}

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        # Cumulative CPU grows slowly for integral tests.
        return {
            "cpu_usage_seconds": 10.0 + self.lifecycle_snapshots * 0.01,
            "memory_bytes": 100 * 1024**2,
            "source": "fake",
        }

    def run_in_sandbox_django_validator(self, handle: LogicalHandle) -> Dict[str, Any]:
        return {"ok": True, "detail": "fake_django_ok", "failure_class": ""}

    def release(self, handle: LogicalHandle) -> None:
        self.released = True

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.reclaim_called = True
        self.released = True
        return {"logical_deleted": True, "physically_reclaimed": True}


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
        self.assertTrue(adapter.reclaim_called)

    def test_idle_mode_no_hidden_resume_and_followup_includes_transport(self):
        clock = FakeClock()
        adapter = FakeAdapter()

        def sleeper(seconds: float) -> None:
            if seconds >= 1:
                adapter._in_idle = True
            clock.sleep(seconds)
            adapter._in_idle = False

        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(
                reference_mode=False,
                idle_seconds=10,
                poll_interval_s=0.01,
                lifecycle_poll_interval_s=5,
                resource_sample_interval_s=5,
            ),
            clock=clock,
            sleeper=sleeper,
        )
        events = driver.run()
        names = [e.name for e in events]
        self.assertEqual(names.count("idle_begin"), 3)
        self.assertEqual(names.count("transport_paused"), 3)
        self.assertEqual(names.count("transport_resumed"), 0)
        self.assertEqual(adapter.resume_transport_calls, 0)
        self.assertEqual(adapter.pause_calls, 3)
        self.assertGreaterEqual(adapter.ensure_calls, 3)
        self.assertIn("post_idle_transport", names)
        self.assertIn("post_idle_followup_total", names)
        # Idle measured with monotonic clock (= FakeClock).
        idle_ends = [e for e in events if e.name == "idle_end"]
        self.assertEqual(len(idle_ends), 3)
        for e in idle_ends:
            self.assertAlmostEqual(e.payload["measured_seconds"], 10.0, places=3)
            self.assertIn("resource_integrals", e.payload)
        self.assertEqual(adapter.status_polls_during_idle, 0)
        self.assertGreater(adapter.lifecycle_snapshots, 0)
        self.assertTrue(adapter.released)

    def test_explicit_suspend_resume_calls_sandbox_hooks(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(
                reference_mode=False,
                idle_seconds=5,
                experiment_kind=EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
                lifecycle_poll_interval_s=5,
                resource_sample_interval_s=5,
            ),
            clock=clock,
            sleeper=clock.sleep,
        )
        driver.run()
        self.assertEqual(adapter.suspend_calls, 3)
        self.assertEqual(adapter.resume_sandbox_calls, 3)
        self.assertEqual(adapter.resume_transport_calls, 0)

    def test_release_on_verify_failure(self):
        clock = FakeClock()
        adapter = FakeAdapter()

        def boom_read(handle: LogicalHandle) -> Mapping[str, str]:
            return {"edit_file.py": "x"}

        adapter.read_workspace = boom_read  # type: ignore[method-assign]
        adapter.read_workspace_detailed = lambda handle: {  # type: ignore[method-assign]
            "files": {"edit_file.py": "x"},
            "path_status": {
                "edit_file.py": "present",
                "reproduce_issue.py": "missing",
                "django/contrib/auth/validators.py": "missing",
            },
            "transport_ok": True,
            "error": "",
        }
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        with self.assertRaises(AssertionError):
            driver.run()
        self.assertTrue(adapter.released)

    def test_strict_replay_status_requires_exit_code_and_progress(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(require_replay_exit_status=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        job = JobHandle(job_id="job-1-4", start_step=1, end_step=4)
        adapter.status = lambda handle, job: {  # type: ignore[method-assign]
            "status": "COMPLETED",
            "job_id": job.job_id,
        }
        with self.assertRaisesRegex(RuntimeError, "replay_exit_status_unavailable"):
            driver._wait_job(
                LogicalHandle(platform="fake", identity="fake-1", meta={}),
                job,
            )

        adapter.status = lambda handle, job: {  # type: ignore[method-assign]
            "status": "COMPLETED",
            "exit_code": 1,
            "completed_step": 4,
        }
        with self.assertRaisesRegex(RuntimeError, "replay_command_failure"):
            driver._wait_job(
                LogicalHandle(platform="fake", identity="fake-1", meta={}),
                job,
            )

        adapter.status = lambda handle, job: {  # type: ignore[method-assign]
            "status": "COMPLETED",
            "exit_code": 0,
            "completed_step": 3,
        }
        with self.assertRaisesRegex(RuntimeError, "replay_command_failure"):
            driver._wait_job(
                LogicalHandle(platform="fake", identity="fake-1", meta={}),
                job,
            )

    def test_strict_replay_status_accepts_successful_complete_range(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        adapter.status = lambda handle, job: {  # type: ignore[method-assign]
            "status": "COMPLETED",
            "exit_code": 0,
            "completed_step": job.end_step,
        }
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(require_replay_exit_status=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        job = JobHandle(job_id="job-1-4", start_step=1, end_step=4)
        status = driver._wait_job(
            LogicalHandle(platform="fake", identity="fake-1", meta={}),
            job,
        )
        self.assertEqual(status["exit_code"], 0)
        self.assertEqual(status["completed_step"], 4)

    def test_idle_records_composite_post_idle_replay_latency(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=False, idle_seconds=10),
            clock=clock,
            sleeper=clock.sleep,
        )
        events = driver.run()
        composite = [
            event for event in events
            if event.name == "post_idle_to_next_replay_completion"
        ]
        followups = [
            event for event in events if event.name == "post_idle_followup_total"
        ]
        checkpoint_latencies = [
            event for event in events
            if event.name == "post_idle_checkpoint_verification_latency"
        ]
        self.assertEqual(len(composite), 3)
        self.assertEqual(len(followups), 3)
        self.assertEqual(len(checkpoint_latencies), 3)
        self.assertTrue(all(event.payload["duration_s"] >= 0 for event in composite))
        self.assertTrue(all(event.payload["duration_s"] >= 0 for event in checkpoint_latencies))


class ResourceIntegralTests(unittest.TestCase):
    def test_integrals(self):
        from benchmark.metrics.resources import ResourcePoint, summarize_window

        pts = [
            ResourcePoint(t_mono=0.0, cpu_usage_seconds=1.0, memory_bytes=1 * 1024**3, source="t"),
            ResourcePoint(t_mono=10.0, cpu_usage_seconds=3.0, memory_bytes=1 * 1024**3, source="t"),
        ]
        s = summarize_window(pts)
        self.assertAlmostEqual(s["cpu_seconds"], 2.0, places=6)
        self.assertAlmostEqual(s["memory_gib_seconds"], 10.0, places=6)
        self.assertEqual(s["cpu_counter_resets"], 0)

    def test_counter_reset_and_missing_samples_not_zero_filled(self):
        from benchmark.metrics.resources import ResourcePoint, summarize_window

        pts = [
            ResourcePoint(
                t_mono=0.0,
                cpu_usage_seconds=5.0,
                memory_bytes=None,
                source="a",
                cgroup_identity="uid:/cg",
            ),
            ResourcePoint(
                t_mono=5.0,
                cpu_usage_seconds=1.0,
                memory_bytes=2 * 1024**3,
                source="a",
                cgroup_identity="uid:/cg",
            ),
            ResourcePoint(
                t_mono=10.0,
                cpu_usage_seconds=None,
                memory_bytes=2 * 1024**3,
                unavailable_reason="gap",
                cgroup_identity="uid:/cg",
            ),
            ResourcePoint(
                t_mono=15.0,
                cpu_usage_seconds=3.0,
                memory_bytes=2 * 1024**3,
                source="a",
                cgroup_identity="uid:/cg",
            ),
        ]
        s = summarize_window(pts)
        self.assertEqual(s["cpu_counter_resets"], 1)
        # Missing-data intervals break the segment: do not bridge 1.0 → 3.0 across the gap.
        self.assertIsNone(s["cpu_seconds"])
        # Memory remains contiguous for samples that have memory_bytes.
        self.assertIsNotNone(s["memory_gib_seconds"])
        self.assertEqual(s["missing_cpu_samples"], 1)
        self.assertEqual(s["missing_memory_samples"], 1)
        self.assertIn("gap", s["unavailable_reasons"])
        self.assertIn("measurement_coverage", s)
        self.assertGreater(s["measurement_coverage"]["skipped_interval_count"], 0)

    def test_cgroup_identity_change_breaks_integration(self):
        from benchmark.metrics.resources import ResourcePoint, summarize_window

        pts = [
            ResourcePoint(
                t_mono=0.0,
                cpu_usage_seconds=1.0,
                memory_bytes=1 * 1024**3,
                source="cgroup_v2_ssh",
                cgroup_identity="uid-a:/cg1",
            ),
            ResourcePoint(
                t_mono=10.0,
                cpu_usage_seconds=5.0,
                memory_bytes=1 * 1024**3,
                source="cgroup_v2_ssh",
                cgroup_identity="uid-b:/cg2",
            ),
        ]
        s = summarize_window(pts)
        self.assertEqual(s["cgroup_identity_changes"], 1)
        self.assertIsNone(s["cpu_seconds"])
        self.assertIsNone(s["memory_gib_seconds"])
        self.assertEqual(s["measurement_coverage"]["valid_cpu_seconds"], 0.0)

    def test_idle_end_persists_raw_samples(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=False, idle_seconds=10, lifecycle_poll_interval_s=5),
            clock=clock,
            sleeper=clock.sleep,
        )
        events = driver.run()
        idle_ends = [e for e in events if e.name == "idle_end"]
        self.assertEqual(len(idle_ends), 3)
        for e in idle_ends:
            samples = e.payload.get("raw_resource_samples") or []
            self.assertGreaterEqual(len(samples), 2)
            self.assertIn("t_mono", samples[0])
            self.assertIn("measurement_coverage", e.payload)

    def test_run_success_emitted_only_after_successful_cleanup(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        events = driver.run()
        names = [e.name for e in events]
        self.assertIn("workload_success", names)
        self.assertIn("run_success", names)
        self.assertLess(names.index("workload_success"), names.index("release"))
        self.assertLess(names.index("release"), names.index("run_success"))

    def test_cleanup_logical_failure_raises_after_workload_success(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        adapter.release_with_reclaim = lambda handle: {  # type: ignore[method-assign]
            "logical_deleted": False,
            "physically_reclaimed": None,
            "error": "still_present",
        }
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        with self.assertRaisesRegex(RuntimeError, "cleanup_logical_delete_failed"):
            driver.run()

    def test_primary_failure_preserved_when_cleanup_also_fails(self):
        clock = FakeClock()
        adapter = FakeAdapter()

        def boom_status(handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
            raise RuntimeError("primary_boom")

        adapter.status = boom_status  # type: ignore[method-assign]

        def boom_release(handle: LogicalHandle) -> Dict[str, Any]:
            raise RuntimeError("cleanup_boom")

        adapter.release_with_reclaim = boom_release  # type: ignore[method-assign]
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        with self.assertRaisesRegex(RuntimeError, "primary_boom"):
            driver.run()
        names = [e.name for e in driver.events]
        self.assertIn("cleanup_error_suppressed_after_primary_failure", names)

    def test_trace_sha256_failure_blocks_run(self):
        clock = FakeClock()
        adapter = FakeAdapter()
        adapter.verify_trace_sha256 = lambda handle, expected: {  # type: ignore[method-assign]
            "ok": False,
            "actual": "deadbeef",
            "expected": expected,
            "failure_class": "trace_sha256_mismatch",
        }
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        with self.assertRaisesRegex(RuntimeError, "trace_sha256"):
            driver.run({"trace_sha256": "abc"})


class VerifierTransportClassTests(unittest.TestCase):
    def test_missing_vs_transport(self):
        from benchmark.verifiers import django_11099 as v

        results = v.evaluate_checkpoint(
            1,
            {},
            last_completed_step=4,
            path_status={
                "edit_file.py": "transport_failure",
                "django/contrib/auth/validators.py": "missing",
            },
        )
        by_id = {r.assertion_id: r for r in results}
        self.assertEqual(by_id["A_edit_file_present"].failure_class, "transport_failure")
        self.assertEqual(by_id["A_validators_path"].failure_class, "application_state_loss")


if __name__ == "__main__":
    unittest.main()
