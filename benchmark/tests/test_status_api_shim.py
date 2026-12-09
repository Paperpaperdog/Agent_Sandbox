"""Tests for the replay status API compatibility shim."""

from __future__ import annotations

import threading
import unittest
from typing import Any, Dict, Optional

from benchmark.workloads.sweperf.status_api_shim import patch_execution_state


class FakeExecutionState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jobs: Dict[str, Dict[str, Any]] = {
            "job-1": {
                "status": "COMPLETED",
                "exit_code": 0,
                "completed_step": 4,
            }
        }

    def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            return {"job_id": job_id, "status": job["status"]}


class StatusApiShimTests(unittest.TestCase):
    def test_adds_exit_code_and_completed_step_to_status(self) -> None:
        patch_execution_state({"ExecutionState": FakeExecutionState})
        state = FakeExecutionState()

        self.assertEqual(
            state.get_job_status("job-1"),
            {
                "job_id": "job-1",
                "status": "COMPLETED",
                "exit_code": 0,
                "completed_step": 4,
            },
        )
        self.assertIsNone(state.get_job_status("unknown"))


if __name__ == "__main__":
    unittest.main()
