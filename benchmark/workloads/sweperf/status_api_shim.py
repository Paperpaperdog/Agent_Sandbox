"""Expose per-job replay results through the SWE-perf status endpoint."""

from __future__ import annotations

import runpy
import sys
from typing import Any, Mapping


def patch_execution_state(namespace: Mapping[str, Any]) -> None:
    """Add exit_code and completed_step to terminal job status responses."""
    state_type = namespace.get("ExecutionState")
    if state_type is None:
        raise RuntimeError("replay.py does not define ExecutionState")

    original = state_type.get_job_status

    def get_job_status(self: Any, job_id: str) -> Any:
        result = original(self, job_id)
        if result is None:
            return result
        lock = getattr(self, "lock")
        jobs = getattr(self, "jobs")
        with lock:
            job = jobs.get(job_id)
            if job is not None:
                for field in ("exit_code", "completed_step"):
                    value = job.get(field)
                    if value is not None:
                        result[field] = value
        return result

    state_type.get_job_status = get_job_status


def main() -> None:
    replay = runpy.run_path("/replay.py", run_name="sweperf_replay")
    patch_execution_state(replay)
    replay["main"]()


if __name__ == "__main__":
    main()
