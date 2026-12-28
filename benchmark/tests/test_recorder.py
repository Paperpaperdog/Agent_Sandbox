"""Tests for structured event recorder (v1 compatibility + v2 single-capture clock)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from benchmark.metrics.recorder import (
    DEFAULT_CLOCK_DOMAIN,
    EventRecorder,
    duration_ms,
    duration_s,
)
from benchmark.scenarios.scenario_a import ScenarioAConfig, ScenarioADriver
from benchmark.tests.test_scenario_a_orchestration import FakeAdapter, FakeClock
from benchmark.validation.extract_cell_metrics import extract_cell_metrics


class RecorderTests(unittest.TestCase):
    def test_jsonl_and_driver_integration_v1_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            recorder = EventRecorder(run_dir)
            clock = FakeClock()
            adapter = FakeAdapter()
            driver = ScenarioADriver(
                adapter,
                ScenarioAConfig(reference_mode=True),
                clock=clock,
                sleeper=clock.sleep,
                recorder=recorder,
            )
            driver.run()
            lines = run_dir.joinpath("events.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertGreaterEqual(len(lines), 4)
            records = [json.loads(line) for line in lines]
            first = records[0]
            self.assertEqual(first["name"], "run_begin")
            self.assertIn("t_mono", first)
            self.assertIn("t_mono_ns", first)
            self.assertIsInstance(first["t_mono_ns"], int)
            self.assertEqual(recorder.counts().get("verify"), 4)
            self.assertEqual(recorder.counts().get("acquire_begin"), 1)
            self.assertIn("run_id", first["payload"])
            # v1 readers omit optional v2 keys unless configured.
            for optional_key in (
                "contract_version",
                "logical_session_id",
                "operation_id",
                "parent_operation_id",
                "attempt_id",
                "clock_domain",
            ):
                self.assertNotIn(optional_key, first)
            # Existing v1 metric extractor still reads the JSONL cleanly.
            extracted = extract_cell_metrics(records)
            self.assertIsNotNone(extracted["acquire_latency_s"])
            self.assertEqual(len(extracted["replay_cycle_durations_s"]), 4)

    def test_precaptured_t_mono_ns_does_not_resample_clock_and_exact_duration(self):
        clock_calls = 0

        def _counting_clock_ns() -> int:
            nonlocal clock_calls
            clock_calls += 1
            return 10_000_000_000 + clock_calls * 500_000_000

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            recorder = EventRecorder(
                run_dir,
                clock_ns=_counting_clock_ns,
                contract_version="v2-draft.3",
                logical_session_id="sess-001",
                clock_domain=DEFAULT_CLOCK_DOMAIN,
            )

            t_begin_ns = 1_000_000_000
            t_end_ns = 1_800_000_000
            dur_s = duration_s(
                t_begin_ns,
                t_end_ns,
                start_clock_domain=DEFAULT_CLOCK_DOMAIN,
                end_clock_domain=DEFAULT_CLOCK_DOMAIN,
            )
            dur_ms = duration_ms(t_begin_ns, t_end_ns)

            ev_begin = recorder.emit(
                "acquire_begin",
                t_mono_ns=t_begin_ns,
                operation_id="op-acq-1",
                attempt_id="att-1",
            )
            ev_end = recorder.emit(
                "acquire_end",
                t_mono_ns=t_end_ns,
                operation_id="op-acq-1",
                parent_operation_id="op-sess-1",
                attempt_id="att-1",
                ok=True,
                duration_s=dur_s,
                duration_ms=dur_ms,
            )

            # Clock must never have been sampled by emit() when t_mono_ns was supplied.
            self.assertEqual(clock_calls, 0)
            self.assertEqual(ev_begin.t_mono_ns, t_begin_ns)
            self.assertEqual(ev_end.t_mono_ns, t_end_ns)

            records = [
                json.loads(line)
                for line in run_dir.joinpath("events.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(records), 2)
            r_begin, r_end = records
            # Exact boundary equality between persisted timestamps and logged duration.
            self.assertEqual(r_end["t_mono_ns"] - r_begin["t_mono_ns"], 800_000_000)
            self.assertEqual(r_end["t_mono"] - r_begin["t_mono"], r_end["payload"]["duration_s"])
            self.assertEqual(r_end["payload"]["duration_ms"], 800.0)
            # All v2 correlation fields persisted at top level.
            self.assertEqual(r_end["contract_version"], "v2-draft.3")
            self.assertEqual(r_end["logical_session_id"], "sess-001")
            self.assertEqual(r_end["operation_id"], "op-acq-1")
            self.assertEqual(r_end["parent_operation_id"], "op-sess-1")
            self.assertEqual(r_end["attempt_id"], "att-1")
            self.assertEqual(r_end["clock_domain"], DEFAULT_CLOCK_DOMAIN)

    def test_precaptured_float_t_mono_persisted_unchanged(self):
        clock_calls = 0

        def _counting_clock() -> float:
            nonlocal clock_calls
            clock_calls += 1
            return 999.0

        with tempfile.TemporaryDirectory() as tmp:
            recorder = EventRecorder(Path(tmp) / "run", clock=_counting_clock)
            ev1 = recorder.emit("segment_begin", t_mono=12.25)
            ev2 = recorder.emit("segment_end", t_mono=13.50, duration_s=13.50 - 12.25)
            self.assertEqual(clock_calls, 0)
            self.assertEqual(ev1.t_mono, 12.25)
            self.assertEqual(ev1.t_mono_ns, 12_250_000_000)
            self.assertEqual(ev2.t_mono - ev1.t_mono, ev2.payload["duration_s"])

    def test_capture_now_samples_custom_clock_once(self):
        clock_calls = 0

        def _step_clock() -> float:
            nonlocal clock_calls
            clock_calls += 1
            return float(clock_calls)

        with tempfile.TemporaryDirectory() as tmp:
            recorder = EventRecorder(Path(tmp) / "run", clock=_step_clock)
            sec, ns = recorder.capture_now()
            self.assertEqual(clock_calls, 1)
            self.assertEqual(sec, 1.0)
            self.assertEqual(ns, 1_000_000_000)
            ev = recorder.emit("test_ev", t_mono=sec, t_mono_ns=ns)
            self.assertEqual(clock_calls, 1)
            self.assertEqual(ev.t_mono_ns, 1_000_000_000)

    def test_rejects_reversed_inconsistent_and_mismatched_clock_timestamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorder = EventRecorder(Path(tmp) / "run")
            recorder.emit("ev1", t_mono_ns=5_000_000_000)
            # Equal timestamp is allowed (e.g., synthetic instant).
            recorder.emit("ev2", t_mono_ns=5_000_000_000)
            # Reversed timestamp must fail closed.
            with self.assertRaises(ValueError):
                recorder.emit("ev3", t_mono_ns=4_999_999_999)
            # Mismatched t_mono vs t_mono_ns must fail closed.
            with self.assertRaises(ValueError):
                recorder.emit("ev4", t_mono=6.0, t_mono_ns=7_000_000_000)
            # NaN / negative timestamps must fail closed.
            with self.assertRaises(ValueError):
                recorder.emit("ev5", t_mono=float("nan"))
            with self.assertRaises(ValueError):
                recorder.emit("ev6", t_mono_ns=-1)
            with self.assertRaises(ValueError):
                recorder.emit("ev7", t_mono_ns=True)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            duration_ms(2_000_000, 1_000_000)
        with self.assertRaises(ValueError):
            duration_ms(
                1_000_000,
                2_000_000,
                start_clock_domain="driver_monotonic",
                end_clock_domain="remote_server",
            )


if __name__ == "__main__":
    unittest.main()
