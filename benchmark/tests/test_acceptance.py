"""Offline tests for Scenario A acceptance checker and matrix expansion."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from benchmark.validation.acceptance import evaluate_events, evaluate_run_dir


def _evt(name: str, **payload: object) -> dict:
    return {"name": name, "t_mono": 0.0, "payload": payload}


def _terminal(step: int, exit_code: int = 0) -> dict:
    return _evt(
        "replay_terminal",
        status="COMPLETED",
        raw={"status": "COMPLETED", "exit_code": exit_code, "completed_step": step},
    )


def _successful_reference_events(*, physical: bool | None = True) -> list[dict]:
    events = [
        _evt("run_begin"),
        _evt("trace_sha256_verify", ok=True, actual="abc", expected="abc"),
        _evt("acquire"),
    ]
    for step in (4, 8, 12, 15):
        events.append(_evt("replay_submit", end=step))
        events.append(_terminal(step))
        events.append(_evt("verify", cycle=step // 4, results=[{"ok": True}]))
    events.append(_evt("workload_success"))
    events.append(
        _evt(
            "release",
            reclaim={
                "logical_deleted": True,
                "physically_reclaimed": physical,
                "unavailable_reason": None if physical is True else "cgroup_reclaim_not_observed",
            },
        )
    )
    if physical is True:
        events.append(_evt("run_success", reclaim={"logical_deleted": True, "physically_reclaimed": True}))
    elif physical is None:
        events.append(
            _evt(
                "run_success",
                reclaim={"logical_deleted": True, "physically_reclaimed": None},
            )
        )
    return events


class AcceptanceTests(unittest.TestCase):
    def test_pass_reference(self) -> None:
        result = evaluate_events(_successful_reference_events(), mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "PASS")
        self.assertEqual(result.reasons, [])

    def test_fail_wrong_completed_step(self) -> None:
        events = _successful_reference_events()
        for e in events:
            if e["name"] == "replay_terminal" and e["payload"]["raw"]["completed_step"] == 15:
                e["payload"]["raw"]["completed_step"] = 14
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertTrue(any("completed_steps_mismatch" in r for r in result.reasons))

    def test_fail_assertion(self) -> None:
        events = _successful_reference_events()
        for e in events:
            if e["name"] == "verify":
                e["payload"]["results"] = [{"ok": False, "assertion_id": "A_x"}]
                break
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertIn("verify_assertion_failed", result.reasons)

    def test_fail_cleanup_logical(self) -> None:
        events = _successful_reference_events()
        for e in events:
            if e["name"] == "release":
                e["payload"]["reclaim"]["logical_deleted"] = False
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")

    def test_blocked_missing_events(self) -> None:
        result = evaluate_events([], mode="reference")
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertIn("missing_events_jsonl", result.reasons)

    def test_blocked_missing_physical_evidence(self) -> None:
        result = evaluate_events(
            _successful_reference_events(physical=None),
            mode="reference",
            exit_code=0,
        )
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertIn("physical_reclaim_evidence_unavailable", result.reasons)

    def test_blocked_missing_trace_evidence(self) -> None:
        events = [e for e in _successful_reference_events() if e["name"] != "trace_sha256_verify"]
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertIn(result.verdict, {"BLOCKED", "FAIL"})
        self.assertTrue(any("trace_sha256_verify_missing" in r for r in result.reasons))

    def test_fail_incomplete_logs_nonzero_exit(self) -> None:
        events = [_evt("run_begin"), _evt("run_failure", error="boom")]
        result = evaluate_events(events, mode="reference", exit_code=1)
        self.assertEqual(result.verdict, "FAIL")

    def test_idle_requires_three_windows_and_latency_metrics(self) -> None:
        events = _successful_reference_events()
        # Reference events lack idle metrics → FAIL for idle mode.
        result = evaluate_events(events, mode="idle", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertTrue(any("idle_window_count" in r for r in result.reasons))

        for _ in range(3):
            events.append(_evt("idle_begin", seconds=243))
            events.append(_evt("idle_end", measured_seconds=243.0, requested_seconds=243.0))
            events.append(_evt("post_idle_checkpoint_verification_latency", duration_s=1.0))
            events.append(_evt("post_idle_followup_total", duration_s=2.0))
            events.append(_evt("post_idle_to_next_replay_completion", duration_s=3.0))
            events.append(_evt("verify", cycle=1, results=[{"ok": True}]))
        # Add 3 more verifies to reach >=7
        # already added 3; reference had 4 → 7
        result = evaluate_events(events, mode="idle", exit_code=0)
        self.assertEqual(result.verdict, "PASS", result.reasons)

    def test_evaluate_run_dir_reads_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            events = _successful_reference_events()
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(e) for e in events) + "\n"
            )
            (run_dir / "run_meta.json").write_text(json.dumps({"mode": "reference"}))
            Path(str(run_dir) + ".exit_code").write_text("0\n")
            result = evaluate_run_dir(run_dir)
            self.assertEqual(result.verdict, "PASS")

    def test_matrix_combo_expansion(self) -> None:
        platforms = ["native_pod", "substrate", "agent_sandbox"]
        modes = ["reference", "idle"]
        combos = [f"{p} {m}" for p in platforms for m in modes]
        self.assertEqual(len(combos), 6)
        self.assertEqual(combos[0], "native_pod reference")
        self.assertEqual(combos[-1], "agent_sandbox idle")
        # Future platforms are named but not silently mixed into defaults.
        future = ["opensandbox_batch", "opensandbox_fast"]
        self.assertTrue(set(future).isdisjoint(platforms))


if __name__ == "__main__":
    unittest.main()
