"""Tests for structured event recorder."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from benchmark.metrics.recorder import EventRecorder
from benchmark.scenarios.scenario_a import ScenarioAConfig, ScenarioADriver
from benchmark.tests.test_scenario_a_orchestration import FakeAdapter, FakeClock


class RecorderTests(unittest.TestCase):
    def test_jsonl_and_driver_integration(self):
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
            first = json.loads(lines[0])
            self.assertEqual(first["name"], "run_begin")
            self.assertEqual(recorder.counts().get("verify"), 4)
            self.assertEqual(recorder.counts().get("acquire_begin"), 1)
            self.assertIn("run_id", first["payload"])


if __name__ == "__main__":
    unittest.main()
