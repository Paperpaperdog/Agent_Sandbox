"""Unit tests for Scenario A driver orchestration (fake adapter/clock)."""

from __future__ import annotations

import unittest
from typing import Any, Dict, List, Mapping, Optional

from benchmark.adapters.base import JobHandle, LogicalHandle
from benchmark.scenarios.scenario_a import (
    CONTRACT_VERSION,
    EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
    EXPERIMENT_NATIVE_IDLE,
    EXPERIMENT_ZERO_GAP_CONTROL,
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

    def test_non_positive_dt_guarded_and_logged_in_coverage(self):
        from benchmark.metrics.resources import (
            ResourcePoint,
            integrate_cpu_seconds,
            measurement_coverage,
            summarize_window,
        )

        # Duplicate timestamp (dt=0) and reversed timestamp (dt=-1) must not be
        # integrated into CPU-seconds and must be logged as non_positive_dt.
        pts = [
            ResourcePoint(t_mono=5.0, cpu_usage_seconds=1.0, memory_bytes=1 * 1024**3, source="t"),
            ResourcePoint(t_mono=5.0, cpu_usage_seconds=4.0, memory_bytes=1 * 1024**3, source="t"),
            ResourcePoint(t_mono=4.0, cpu_usage_seconds=6.0, memory_bytes=1 * 1024**3, source="t"),
            ResourcePoint(t_mono=10.0, cpu_usage_seconds=7.5, memory_bytes=1 * 1024**3, source="t"),
        ]
        # Only the valid [4.0 -> 10.0] interval contributes (7.5 - 6.0 = 1.5).
        self.assertAlmostEqual(integrate_cpu_seconds(pts), 1.5, places=6)
        cov = measurement_coverage(pts)
        non_pos = [
            item for item in cov["skipped_intervals"] if item["reason"] == "non_positive_dt"
        ]
        # 2 bad intervals x 2 metrics (cpu + memory) = 4 skipped entries.
        self.assertEqual(len(non_pos), 4)
        summary = summarize_window(pts)
        self.assertFalse(summary["integrals_valid"])

    def test_measurement_coverage_uses_explicit_window_duration_denominator(self):
        from benchmark.metrics.resources import (
            ResourcePoint,
            measurement_coverage,
            summarize_window,
        )

        pts = [
            ResourcePoint(t_mono=0.0, cpu_usage_seconds=1.0, memory_bytes=1 * 1024**3, source="t"),
            ResourcePoint(t_mono=5.0, cpu_usage_seconds=2.0, memory_bytes=1 * 1024**3, source="t"),
        ]
        cov = measurement_coverage(pts, window_duration_s=10.0)
        self.assertAlmostEqual(cov["span_seconds"], 5.0, places=6)
        self.assertAlmostEqual(cov["window_duration_s"], 10.0, places=6)
        self.assertAlmostEqual(cov["cpu_coverage_ratio"], 0.5, places=6)
        self.assertAlmostEqual(cov["memory_coverage_ratio"], 0.5, places=6)
        summary = summarize_window(pts, window_duration_s=10.0)
        self.assertAlmostEqual(summary["measurement_coverage"]["cpu_coverage_ratio"], 0.5, places=6)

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


class SyntheticClockAdapter(FakeAdapter):
    """Deterministic adapter advancing a shared synthetic clock at each milestone."""

    def __init__(self, clock: FakeClock, *, sample_cost_s: float = 0.0) -> None:
        super().__init__()
        self.clock = clock
        self.sample_cost_s = sample_cost_s
        self.call_log: List[str] = []
        self.prepare_calls = 0
        self.probe_calls = 0

    def prepare(self, config: Mapping[str, Any]) -> Dict[str, Any]:
        self.prepare_calls += 1
        self.call_log.append("prepare")
        self.clock.sleep(5.0)  # Must remain strictly outside LC01/LC02.
        return {"prepared": True}

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        self.call_log.append("acquire")
        self.clock.sleep(0.800)  # LC01 = 800 ms
        meta = dict(config)
        meta["health"] = {"status": "UP", "last_completed_step": 0}
        return LogicalHandle(platform=self.name, identity="fake-1", meta=meta)

    def probe_first_command(self, handle: LogicalHandle, nonce: str) -> Dict[str, Any]:
        self.probe_calls += 1
        self.call_log.append("probe_first_command")
        self.clock.sleep(0.200)  # LC02 = 800 + 200 = 1000 ms
        return {
            "ok": True,
            "nonce": nonce,
            "stdout": nonce,
            "stderr": "",
            "exit_code": 0,
            "transport": "synthetic_probe",
        }

    def verify_trace_sha256(self, handle: LogicalHandle, expected: str) -> Dict[str, Any]:
        self.call_log.append("verify_trace_sha256")
        self.clock.sleep(0.100)  # Outside LC02 & LC05
        return super().verify_trace_sha256(handle, expected)

    def sample_resources(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("sample_resources")
        if self.sample_cost_s:
            self.clock.sleep(self.sample_cost_s)
        return super().sample_resources(handle)

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        self.call_log.append(f"execute_range:{start_step}-{end_step}")
        self.clock.sleep(0.900)  # LC03 = 900 ms
        return super().execute_range(handle, start_step, end_step)

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]:
        out = super().status(handle, job)
        out["server_exec_ms"] = 850.0
        return out

    def read_workspace_detailed(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("verify_read")
        self.clock.sleep(0.250)  # LC04 = 250 ms -> LC05 = 1150 ms
        return super().read_workspace_detailed(handle)

    def pause_transport(self) -> None:
        self.call_log.append("pause_transport")
        self.clock.sleep(0.050)
        super().pause_transport()

    def ensure_transport(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("ensure_transport")
        was_down = not self.transport_up
        if was_down:
            self.clock.sleep(0.250)
        return super().ensure_transport(handle)

    def suspend_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("suspend_sandbox")
        self.clock.sleep(2.500)  # LC08 = 2500 ms
        return super().suspend_sandbox(handle)

    def resume_sandbox(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("resume_sandbox")
        self.clock.sleep(1.200)  # + 0.250 ensure_transport -> LC09 = 1450 ms
        return super().resume_sandbox(handle)

    def release_with_reclaim(self, handle: LogicalHandle) -> Dict[str, Any]:
        self.call_log.append("release_with_reclaim")
        self.clock.sleep(0.900)
        logical_ns = round(self.clock() * 1_000_000_000)
        self.clock.sleep(1.100)
        reclaim_ns = round(self.clock() * 1_000_000_000)
        self.reclaim_called = True
        self.released = True
        return {
            "logical_deleted": True,
            "physically_reclaimed": True,
            "logical_deleted_t_mono_ns": logical_ns,
            "logical_deleted_t_mono": logical_ns / 1_000_000_000.0,
            "reclaim_confirmed_t_mono_ns": reclaim_ns,
            "reclaim_confirmed_t_mono": reclaim_ns / 1_000_000_000.0,
        }


class ContractV2LifecycleTests(unittest.TestCase):
    def test_contract_v2_section_8_synthetic_clock_lc01_to_lc11_and_a1_idle(self) -> None:
        import json
        import tempfile
        from pathlib import Path
        from benchmark.metrics.recorder import EventRecorder

        clock = FakeClock()
        adapter = SyntheticClockAdapter(clock)
        with tempfile.TemporaryDirectory() as tmp:
            rec = EventRecorder(
                Path(tmp),
                clock=clock,
                contract_version=CONTRACT_VERSION,
                logical_session_id="run-v2-s8",
            )
            driver = ScenarioADriver(
                adapter,
                ScenarioAConfig(
                    reference_mode=False,
                    idle_seconds=243.0,
                    experiment_kind=EXPERIMENT_NATIVE_IDLE,
                    lifecycle_poll_interval_s=60.0,
                    resource_sample_interval_s=60.0,
                    run_id="run-v2-s8",
                    require_replay_exit_status=True,
                ),
                clock=clock,
                sleeper=clock.sleep,
                recorder=rec,
            )
            events = driver.run({"trace_sha256": "a" * 64})
            jsonl = [
                json.loads(line)
                for line in (Path(tmp) / "events.jsonl").read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(adapter.prepare_calls, 1)
        self.assertEqual(adapter.probe_calls, 1)
        # Single-capture invariant: in-memory Event.t_mono_ns matches persisted JSONL exactly.
        self.assertEqual(len(events), len(jsonl))
        for ev, row in zip(events, jsonl):
            self.assertEqual(ev.name, row["name"])
            self.assertEqual(ev.t_mono_ns, row["t_mono_ns"])
            self.assertEqual(row["contract_version"], CONTRACT_VERSION)
            self.assertEqual(row["logical_session_id"], "run-v2-s8")

        def first(name: str) -> Any:
            return next(e for e in events if e.name == name)

        # prepare() ran BEFORE acquire_request and took 5.0 s (excluded from LC01/LC02).
        acq_req = first("acquire_request")
        svc_ready = first("service_ready")
        probe_pass = first("first_probe_pass")
        self.assertAlmostEqual(acq_req.t_mono, 5.0, places=6)
        self.assertAlmostEqual(svc_ready.payload["lc01_ms"], 800.0, places=6)
        self.assertAlmostEqual(probe_pass.payload["lc02_ms"], 1000.0, places=6)

        # Diagnostics (trace_sha256 + post_acquire sample) ran AFTER first_probe_pass
        # and BEFORE Cycle 1 segment_request.
        seg1_req = first("segment_request")
        self.assertGreater(seg1_req.t_mono_ns, probe_pass.t_mono_ns)
        term1 = first("terminal_validated")
        chk1 = first("segment_checkpoint_pass")
        self.assertAlmostEqual(term1.payload["lc03_ms"], 900.0, places=6)
        self.assertEqual(term1.payload["server_exec_ms"], 850.0)
        self.assertAlmostEqual(chk1.payload["lc04_ms"], 250.0, places=6)
        self.assertAlmostEqual(chk1.payload["lc05_ms"], 1150.0, places=6)

        # A1 idle anchored at segment_checkpoint_pass: post_cycle_1 sample + pause_transport
        # must NOT shift return_request past prior_checkpoint_pass + 243.0 s.
        ret1 = first("return_request")
        self.assertAlmostEqual(
            (ret1.t_mono_ns - chk1.t_mono_ns) / 1e9, 243.0, places=6
        )
        self.assertAlmostEqual(ret1.payload["application_idle_s"], 243.0, places=6)
        self.assertIsNone(ret1.payload["suspended_residence_s"])

        # LC06 (ensure_transport 250 ms + prior verify 250 ms = 500 ms)
        # LC07 (LC06 500 ms + Cycle 2 replay 900 ms + Cycle 2 verify 250 ms = 1650 ms)
        prior1 = first("prior_checkpoint_pass")
        next1 = first("next_checkpoint_pass")
        self.assertAlmostEqual(prior1.payload["lc06_ms"], 500.0, places=6)
        self.assertAlmostEqual(next1.payload["lc07_ms"], 1650.0, places=6)

        # Cleanup LC10 = 900 ms, LC11 = 2000 ms (distinct timestamps).
        rel_req = first("release_request")
        log_del = first("logical_deleted")
        rec_conf = first("reclaim_confirmed")
        self.assertAlmostEqual(log_del.payload["lc10_ms"], 900.0, places=6)
        self.assertAlmostEqual(rec_conf.payload["lc11_ms"], 2000.0, places=6)
        self.assertEqual(log_del.t_mono_ns - rel_req.t_mono_ns, 900_000_000)
        self.assertEqual(rec_conf.t_mono_ns - rel_req.t_mono_ns, 2_000_000_000)

    def test_a0_zero_gap_control_has_zero_sleep_and_records_real_gap(self) -> None:
        clock = FakeClock()
        adapter = SyntheticClockAdapter(clock)
        sleep_calls: List[float] = []

        def tracked_sleep(s: float) -> None:
            sleep_calls.append(s)
            clock.sleep(s)

        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(
                reference_mode=False,
                idle_seconds=243.0,  # Ignored in A0 zero_gap_control
                experiment_kind=EXPERIMENT_ZERO_GAP_CONTROL,
                run_id="run-a0",
            ),
            clock=clock,
            sleeper=tracked_sleep,
        )
        events = driver.run()
        self.assertEqual(sleep_calls, [])
        self.assertEqual(adapter.pause_calls, 3)
        idle_ends = [e for e in events if e.name == "idle_end"]
        prior_passes = [e for e in events if e.name == "prior_checkpoint_pass"]
        self.assertEqual(len(idle_ends), 3)
        self.assertEqual(len(prior_passes), 3)
        for ie in idle_ends:
            self.assertEqual(ie.payload["requested_seconds"], 0.0)
            # Actual gap reflects post_cycle sample (0.05) + pause_transport (0.05) + idle_start sample (0.05).
            self.assertGreater(ie.payload["application_idle_s"], 0.0)
        for pp in prior_passes:
            self.assertAlmostEqual(pp.payload["lc06_ms"], 500.0, places=6)

    def test_a2_waits_after_suspended_confirmed_and_resumes_before_transport(self) -> None:
        clock = FakeClock()
        adapter = SyntheticClockAdapter(clock)
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(
                reference_mode=False,
                idle_seconds=60.0,
                experiment_kind=EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
                lifecycle_poll_interval_s=30.0,
                resource_sample_interval_s=30.0,
                run_id="run-a2",
            ),
            clock=clock,
            sleeper=clock.sleep,
        )
        events = driver.run()
        sus_conf = [e for e in events if e.name == "suspended_confirmed"]
        idle_ends = [e for e in events if e.name == "idle_end"]
        ret_reqs = [e for e in events if e.name == "return_request"]
        res_reqs = [e for e in events if e.name == "resume_request"]
        res_ready = [e for e in events if e.name == "resumed_service_ready"]
        prior_passes = [e for e in events if e.name == "prior_checkpoint_pass"]
        self.assertEqual(len(sus_conf), 3)
        self.assertEqual(len(res_ready), 3)

        # LC08 = 2500 ms; suspended residence = 60.0 s (starts ONLY after suspended_confirmed);
        # application_idle_s includes post_cycle sample + pause_transport + suspend (2.5 s) + 60.0 s.
        for sc, ie, rr, rreq, rdy, pp in zip(
            sus_conf, idle_ends, ret_reqs, res_reqs, res_ready, prior_passes
        ):
            self.assertAlmostEqual(sc.payload["lc08_ms"], 2500.0, places=6)
            self.assertAlmostEqual(ie.payload["suspended_residence_s"], 60.0, places=6)
            self.assertGreater(ie.payload["application_idle_s"], 62.5)
            self.assertEqual(rreq.t_mono_ns, rr.t_mono_ns)
            self.assertAlmostEqual(
                (rr.t_mono_ns - sc.t_mono_ns) / 1e9, 60.0, places=6
            )
            # LC09 = resume_sandbox (1200 ms) + ensure_transport (250 ms) = 1450 ms
            self.assertAlmostEqual(rdy.payload["lc09_ms"], 1450.0, places=6)
            # LC06 = LC09 (1450 ms) + prior verify (250 ms) = 1700 ms
            self.assertAlmostEqual(pp.payload["lc06_ms"], 1700.0, places=6)

        # Verify strict A2 ordering on EVERY return: resume_sandbox MUST precede ensure_transport,
        # and ensure_transport must NOT be called before resume_sandbox!
        for idx, entry in enumerate(adapter.call_log):
            if entry == "resume_sandbox":
                self.assertEqual(adapter.call_log[idx + 1], "ensure_transport")
                self.assertNotEqual(adapter.call_log[idx - 1], "ensure_transport")

    def test_sample_point_records_completion_timestamp_and_duration(self) -> None:
        clock = FakeClock()
        clock.t = 10.0
        adapter = FakeAdapter()

        def slow_sample(handle: LogicalHandle) -> Dict[str, Any]:
            clock.sleep(0.35)
            return {"cpu_usage_seconds": 1.2, "memory_bytes": 1024, "source": "ssh"}

        adapter.sample_resources = slow_sample  # type: ignore[method-assign]
        driver = ScenarioADriver(
            adapter,
            ScenarioAConfig(reference_mode=True),
            clock=clock,
            sleeper=clock.sleep,
        )
        pt = driver._sample_point(LogicalHandle(platform="fake", identity="f1", meta={}))
        self.assertAlmostEqual(pt.t_mono, 10.35, places=6)
        self.assertAlmostEqual(pt.raw["sample_start_t_mono"], 10.0, places=6)
        self.assertAlmostEqual(pt.raw["sample_duration_s"], 0.35, places=6)

    def test_run_py_wires_native_pod_and_substrate_yaml_and_zero_gap_cli(self) -> None:
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import benchmark.run as run_mod

        cfg = {
            "platform": {
                "native_pod": {
                    "namespace": "custom-np-ns",
                    "cpu": "4",
                    "memory": "8Gi",
                    "local_port": 19080,
                },
                "substrate": {
                    "atespace": "custom-ate-ns",
                    "worker_pool": "custom-pool",
                    "worker_image": "ghcr.io/example/ateworker:v1.1.0",
                    "cpu": "4",
                    "memory": "8Gi",
                },
            }
        }
        np_adapter = run_mod._build_adapter(
            "native_pod",
            cfg,
            kubeconfig="/tmp/k.yaml",
            image="img:1",
            digest_label="lbl",
            experiment_kind=EXPERIMENT_NATIVE_IDLE,
        )
        self.assertEqual(np_adapter.namespace, "custom-np-ns")
        self.assertEqual(np_adapter.cpu, "4")
        self.assertEqual(np_adapter.memory, "8Gi")
        self.assertEqual(np_adapter.local_port, 19080)

        sub_adapter = run_mod._build_adapter(
            "substrate",
            cfg,
            kubeconfig="/tmp/k.yaml",
            image="img:1",
            digest_label="lbl",
            experiment_kind=EXPERIMENT_EXPLICIT_SUSPEND_RESUME,
        )
        self.assertEqual(sub_adapter.atespace, "custom-ate-ns")
        self.assertEqual(sub_adapter.worker_pool, "custom-pool")
        self.assertEqual(sub_adapter.worker_image, "ghcr.io/example/ateworker:v1.1.0")
        self.assertEqual(sub_adapter.cpu, "4")
        self.assertEqual(sub_adapter.memory, "8Gi")
        self.assertTrue(sub_adapter.allow_auto_resume_sandbox)

        # CLI --mode zero_gap without trace_sha256 must set expected_trace_sha256_runtime_verified=False.
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run_a0"
            fake = FakeAdapter()
            with (
                patch.object(run_mod, "_build_adapter", return_value=fake),
                patch(
                    "sys.argv",
                    [
                        "run.py",
                        "--platform",
                        "native_pod",
                        "--mode",
                        "zero_gap",
                        "--run-dir",
                        str(run_dir),
                    ],
                ),
            ):
                rc = run_mod.main()
            self.assertEqual(rc, 0)
            meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["mode"], "zero_gap")
            self.assertEqual(meta["experiment_kind"], EXPERIMENT_ZERO_GAP_CONTROL)
            self.assertFalse(meta["expected_trace_sha256_runtime_verified"])
            self.assertEqual(summary["mode"], "zero_gap")


if __name__ == "__main__":
    unittest.main()
