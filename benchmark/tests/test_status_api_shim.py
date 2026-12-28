"""Tests for the replay status API compatibility and v2 instrumentation shim."""

from __future__ import annotations

import http.server
import json
import signal
import threading
import unittest
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from benchmark.workloads.sweperf.status_api_shim import (
    install_signal_handlers,
    patch_execution_state,
    patch_http_handler,
    record_job_timing,
    run_non_mutating_probe,
)


def _make_fake_execution_state_cls():
    class FakeExecutionState:
        def __init__(self) -> None:
            self.lock = threading.Lock()
            self.last_completed_step = 0
            self.jobs: Dict[str, Dict[str, Any]] = {
                "job-1": {
                    "status": "COMPLETED",
                    "exit_code": 0,
                    "completed_step": 4,
                }
            }

        def start_job(self, job_id: str) -> str:
            with self.lock:
                self.jobs[job_id] = {"status": "RUNNING"}
            return job_id

        def complete_job(self, job_id: str, exit_code: int, completed_step: int) -> None:
            with self.lock:
                self.jobs[job_id].update(
                    {
                        "status": "COMPLETED",
                        "exit_code": exit_code,
                        "completed_step": completed_step,
                    }
                )
                self.last_completed_step = completed_step

        def get_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
            with self.lock:
                job = self.jobs.get(job_id)
                if job is None:
                    return None
                return {"job_id": job_id, "status": job["status"]}

    return FakeExecutionState


class StatusApiShimTests(unittest.TestCase):
    def test_adds_exit_code_and_completed_step_to_status(self) -> None:
        state_cls = _make_fake_execution_state_cls()
        patch_execution_state({"ExecutionState": state_cls})
        state = state_cls()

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

    def test_records_server_exec_ms_via_monotonic_hooks_and_helper(self) -> None:
        ticks = iter([10_000_000_000, 10_425_500_000])
        state_cls = _make_fake_execution_state_cls()
        patch_execution_state({"ExecutionState": state_cls}, clock_ns=lambda: next(ticks))
        # Idempotent second patch call must not double-wrap.
        patch_execution_state({"ExecutionState": state_cls}, clock_ns=lambda: next(ticks))

        state = state_cls()
        state.start_job("job-2")
        # Running job has no server_exec_ms yet.
        running = state.get_job_status("job-2")
        assert running is not None
        self.assertNotIn("server_exec_ms", running)

        state.complete_job("job-2", exit_code=0, completed_step=8)
        done = state.get_job_status("job-2")
        assert done is not None
        self.assertEqual(done["exit_code"], 0)
        self.assertEqual(done["completed_step"], 8)
        self.assertAlmostEqual(done["server_exec_ms"], 425.5, places=6)
        self.assertEqual(done["server_clock_domain"], "server_monotonic")

        # Direct helper also populates server_exec_ms and rejects reversed clocks.
        record_job_timing(state, "job-1", 1_000_000_000, 1_125_000_000)
        job1 = state.get_job_status("job-1")
        assert job1 is not None
        self.assertAlmostEqual(job1["server_exec_ms"], 125.0, places=6)
        with self.assertRaises(ValueError):
            record_job_timing(state, "job-1", 2_000_000, 1_000_000)

    def test_sigterm_handler_runs_shutdown_and_exits_cleanly(self) -> None:
        seen_signals: List[int] = []
        exit_codes: List[int] = []
        prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
        prev_sigint = signal.getsignal(signal.SIGINT) if hasattr(signal, "SIGINT") else None
        try:
            installed = install_signal_handlers(
                on_shutdown=lambda sig: seen_signals.append(sig),
                exit_fn=lambda code: exit_codes.append(code),
            )
            self.assertIn(int(signal.SIGTERM), installed)
            handler = installed[int(signal.SIGTERM)]
            handler(int(signal.SIGTERM), None)
            self.assertEqual(seen_signals, [int(signal.SIGTERM)])
            self.assertEqual(exit_codes, [0])
        finally:
            if prev_sigterm is not None:
                signal.signal(signal.SIGTERM, prev_sigterm)
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)

    def test_non_mutating_probe_executes_and_rejects_bad_nonce(self) -> None:
        res = run_non_mutating_probe("probe-nonce-42")
        self.assertTrue(res["ok"])
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["stdout"], "probe-nonce-42")
        self.assertFalse(res["mutated_trace_progress"])
        self.assertGreaterEqual(res["probe_exec_ms"], 0.0)
        self.assertEqual(res["server_clock_domain"], "server_monotonic")

        # Reject shell metacharacters or empty nonces.
        for bad in ("", "a; rm -rf /", "a b", "$(whoami)"):
            with self.assertRaises(ValueError):
                run_non_mutating_probe(bad)

    def test_http_probe_endpoint_does_not_mutate_execution_state(self) -> None:
        state_cls = _make_fake_execution_state_cls()
        patch_execution_state({"ExecutionState": state_cls})
        state = state_cls()
        state.last_completed_step = 4

        class FakeReplayHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    body = json.dumps(
                        {"status": "UP", "last_completed_step": state.last_completed_step}
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)

            def do_POST(self) -> None:  # noqa: N802
                self.send_error(404)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self.assertTrue(patch_http_handler({"FakeReplayHandler": FakeReplayHandler}))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeReplayHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # POST /probe with valid nonce
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/probe",
                data=json.dumps({"nonce": "post-nonce-1"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                post_data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(post_data["ok"])
            self.assertEqual(post_data["stdout"], "post-nonce-1")
            self.assertFalse(post_data["mutated_trace_progress"])

            # GET /probe?nonce=...
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/probe?nonce=get-nonce-2", timeout=10
            ) as resp:
                self.assertEqual(resp.status, 200)
                get_data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(get_data["ok"])
            self.assertEqual(get_data["stdout"], "get-nonce-2")

            # Existing /health route still works and last_completed_step did not change.
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as resp:
                health_data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(health_data["status"], "UP")
            self.assertEqual(health_data["last_completed_step"], 4)
            self.assertEqual(state.last_completed_step, 4)

            # Invalid nonce returns HTTP 400.
            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/probe",
                data=json.dumps({"nonce": "bad;nonce"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=10)
            self.assertEqual(ctx.exception.code, 400)
            ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
