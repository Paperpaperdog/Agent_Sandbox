"""Offline tests for Scenario A acceptance checker, gate, and matrix expansion."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from benchmark.validation.acceptance import evaluate_events, evaluate_run_dir
from benchmark.validation.gate import (
    FULL_CAMPAIGN_MODES,
    FULL_CAMPAIGN_PLATFORMS,
    build_validation_gate_document,
    expected_cell_ids,
    verify_validation_gate,
)


def _evt(name: str, **payload: object) -> dict:
    return {"name": name, "t_mono": 0.0, "payload": payload}


def _terminal(step: int, exit_code: int = 0) -> dict:
    return _evt(
        "replay_terminal",
        status="COMPLETED",
        raw={"status": "COMPLETED", "exit_code": exit_code, "completed_step": step},
    )


def _verify(cycle: int) -> dict:
    return _evt(
        "verify",
        cycle=cycle,
        results=[
            {"assertion_id": f"A_cycle_{cycle}_a", "ok": True},
            {"assertion_id": f"A_cycle_{cycle}_b", "ok": True},
        ],
    )


def _successful_reference_events(*, physical: bool | None = True) -> list[dict]:
    events = [
        _evt("run_begin"),
        _evt(
            "acquire",
            meta={
                "image": "ghcr.io/example/img@sha256:abc",
                "digest_label": "ghcr_public_rebuilt_status_api_v1",
            },
        ),
        _evt("trace_sha256_verify", ok=True, actual="abc", expected="abc"),
        _evt("lifecycle_observe", where="post_acquire", snapshot={"exists": True}),
        _evt(
            "resource_sample",
            where="post_acquire",
            sample={"source": "cgroup_v2_ssh", "cpu_usage_seconds": 1.0, "cgroup_identity": "u1:/cg"},
        ),
    ]
    for idx, step in enumerate((4, 8, 12, 15), start=1):
        events.append(_evt("replay_submit", end=step, cycle=idx))
        events.append(_terminal(step))
        events.append(_verify(idx))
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


def _idle_extras() -> list[dict]:
    extras: list[dict] = []
    for _ in range(3):
        extras.append(_evt("idle_begin", seconds=243))
        extras.append(
            _evt(
                "idle_end",
                measured_seconds=243.0,
                requested_seconds=243.0,
                raw_resource_samples=[
                    {
                        "t_mono": 0.0,
                        "cpu_usage_seconds": 1.0,
                        "memory_bytes": 1e9,
                        "source": "cgroup_v2_ssh",
                        "cgroup_identity": "u1:/cg",
                    },
                    {
                        "t_mono": 243.0,
                        "cpu_usage_seconds": 1.2,
                        "memory_bytes": 1e9,
                        "source": "cgroup_v2_ssh",
                        "cgroup_identity": "u1:/cg",
                    },
                ],
                measurement_coverage={
                    "span_seconds": 243.0,
                    "valid_cpu_seconds": 243.0,
                    "valid_memory_seconds": 243.0,
                    "cpu_coverage_ratio": 1.0,
                    "memory_coverage_ratio": 1.0,
                    "skipped_interval_count": 0,
                },
                resource_integrals={"cpu_seconds": 0.2, "memory_gib_seconds": 243.0},
            )
        )
        extras.append(_evt("lifecycle_observe", where="idle_window", snapshot={"exists": True}))
        extras.append(_evt("post_idle_checkpoint_verification_latency", duration_s=1.0))
        extras.append(_evt("post_idle_followup_total", duration_s=2.0))
        extras.append(_evt("post_idle_to_next_replay_completion", duration_s=3.0))
        extras.append(_verify(1))
    return extras


class AcceptanceTests(unittest.TestCase):
    def test_pass_reference(self) -> None:
        result = evaluate_events(_successful_reference_events(), mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "PASS", result.reasons)
        self.assertEqual(result.reasons, [])
        self.assertTrue(result.checks["workload_correctness"]["ok"])
        self.assertTrue(result.checks["measurement_completeness"]["ok"])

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
                e["payload"]["results"] = [{"assertion_id": "A_x", "ok": False}]
                break
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertIn("verify_assertion_failed", result.reasons)

    def test_fail_empty_assertion_results(self) -> None:
        events = _successful_reference_events()
        for e in events:
            if e["name"] == "verify":
                e["payload"]["results"] = []
                break
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertIn("verify_results_missing_or_empty", result.reasons)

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

    def test_blocked_missing_measurement_evidence(self) -> None:
        events = [
            e
            for e in _successful_reference_events()
            if e["name"] not in {"lifecycle_observe", "resource_sample"}
        ]
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertTrue(result.checks["workload_correctness"]["ok"])
        self.assertFalse(result.checks["measurement_completeness"]["ok"])

    def test_blocked_when_resource_samples_lack_usable_values(self) -> None:
        events = _successful_reference_events()
        for e in events:
            if e["name"] == "resource_sample":
                e["payload"]["sample"] = {
                    "source": "cgroup_v2_ssh",
                    "unavailable_reason": "counters_missing",
                }
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertIn("usable_resource_measurement_missing", result.reasons)

    def test_blocked_when_idle_coverage_fields_are_present_but_invalid(self) -> None:
        events = _successful_reference_events()
        head: list[dict] = []
        tail: list[dict] = []
        body: list[dict] = []
        for e in events:
            if e["name"] in {"workload_success", "release", "run_success"}:
                tail.append(e)
            elif e["name"] in {"replay_submit", "replay_terminal", "verify"}:
                body.append(e)
            else:
                head.append(e)
        cycles = [body[i : i + 3] for i in range(0, len(body), 3)]
        ordered = list(head)
        ordered.extend(cycles[0])
        for cycle_events in cycles[1:]:
            window = self._one_idle_window()
            for item in window:
                if item["name"] == "idle_end":
                    item["payload"]["measurement_coverage"] = {
                        "span_seconds": 243.0,
                        "valid_cpu_seconds": 0.0,
                        "valid_memory_seconds": 0.0,
                        "cpu_coverage_ratio": 0.0,
                        "memory_coverage_ratio": 0.0,
                        "skipped_interval_count": 1,
                    }
                    item["payload"]["resource_integrals"] = {
                        "cpu_seconds": None,
                        "memory_gib_seconds": None,
                    }
            ordered.extend(window)
            ordered.extend(cycle_events)
        ordered.extend(tail)
        result = evaluate_events(ordered, mode="idle", exit_code=0)
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertTrue(
            any("idle_valid_cpu_coverage_missing" in r for r in result.reasons)
            or any("idle_cpu_seconds_integral_missing" in r for r in result.reasons)
        )

    def test_blocked_missing_trace_evidence(self) -> None:
        events = [e for e in _successful_reference_events() if e["name"] != "trace_sha256_verify"]
        result = evaluate_events(events, mode="reference", exit_code=0)
        self.assertEqual(result.verdict, "BLOCKED")
        self.assertTrue(any("trace_sha256_verify_missing" in r for r in result.reasons))

    def test_fail_incomplete_logs_nonzero_exit(self) -> None:
        events = [_evt("run_begin"), _evt("run_failure", error="boom")]
        result = evaluate_events(events, mode="reference", exit_code=1)
        self.assertEqual(result.verdict, "FAIL")

    def _one_idle_window(self) -> list[dict]:
        window: list[dict] = []
        for item in _idle_extras():
            window.append(item)
            if item["name"] == "verify":
                break
        return window

    def test_explicit_suspend_resume_requires_suspend_events(self) -> None:
        events = _successful_reference_events()
        # Insert idle+suspend-shaped gaps without sandbox_* events → fail.
        head: list[dict] = []
        tail: list[dict] = []
        body: list[dict] = []
        for e in events:
            if e["name"] in {"workload_success", "release", "run_success"}:
                tail.append(e)
            elif e["name"] in {"replay_submit", "replay_terminal", "verify"}:
                body.append(e)
            else:
                head.append(e)
        cycles = [body[i : i + 3] for i in range(0, len(body), 3)]
        ordered = list(head)
        ordered.extend(cycles[0])
        for cycle_events in cycles[1:]:
            ordered.extend(self._one_idle_window())
            ordered.extend(cycle_events)
        ordered.extend(tail)
        result = evaluate_events(ordered, mode="explicit_suspend_resume", exit_code=0)
        self.assertEqual(result.verdict, "FAIL", result.reasons)
        self.assertTrue(any("sandbox_suspended_count" in r for r in result.reasons))
        self.assertFalse(result.checks["workload_correctness"]["ok"])
        self.assertTrue(
            any(
                r.startswith("sandbox_suspended_count_")
                for r in result.checks["workload_correctness"]["issues"]
            )
        )
        self.assertTrue(
            any(
                r.startswith("sandbox_resumed_count_")
                for r in result.checks["workload_correctness"]["issues"]
            )
        )

        # Add matching suspend/resume events before each idle window verify path.
        with_hooks: list[dict] = list(head)
        with_hooks.extend(cycles[0])
        for cycle_events in cycles[1:]:
            with_hooks.append(_evt("sandbox_suspended", detail={"state": "ACTOR_STATE_SUSPENDED"}))
            with_hooks.extend(self._one_idle_window())
            with_hooks.append(_evt("sandbox_resumed", detail={"state": "ACTOR_STATE_RUNNING"}, duration_s=0.5))
            with_hooks.extend(cycle_events)
        with_hooks.extend(tail)
        result = evaluate_events(with_hooks, mode="explicit_suspend_resume", exit_code=0)
        self.assertEqual(result.verdict, "PASS", result.reasons)

    def test_idle_requires_raw_samples_and_latency_metrics(self) -> None:
        events = _successful_reference_events()
        result = evaluate_events(events, mode="idle", exit_code=0)
        self.assertEqual(result.verdict, "FAIL")
        self.assertTrue(any("idle_window_count" in r for r in result.reasons))

        head: list[dict] = []
        tail: list[dict] = []
        body: list[dict] = []
        for e in events:
            if e["name"] in {"workload_success", "release", "run_success"}:
                tail.append(e)
            elif e["name"] in {"replay_submit", "replay_terminal", "verify"}:
                body.append(e)
            else:
                head.append(e)
        cycles = [body[i : i + 3] for i in range(0, len(body), 3)]
        ordered = list(head)
        ordered.extend(cycles[0])
        for cycle_events in cycles[1:]:
            ordered.extend(self._one_idle_window())
            ordered.extend(cycle_events)
        ordered.extend(tail)
        result = evaluate_events(ordered, mode="idle", exit_code=0)
        self.assertEqual(result.verdict, "PASS", result.reasons)

    def test_evaluate_run_dir_reads_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            events = _successful_reference_events()
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(e) for e in events) + "\n"
            )
            (run_dir / "run_meta.json").write_text(
                json.dumps(
                    {
                        "mode": "reference",
                        "image": "ghcr.io/example/img@sha256:abc",
                        "digest_label": "ghcr_public_rebuilt_status_api_v1",
                    }
                )
            )
            Path(str(run_dir) + ".exit_code").write_text("0\n")
            result = evaluate_run_dir(run_dir)
            self.assertEqual(result.verdict, "PASS", result.reasons)

    def test_matrix_combo_expansion(self) -> None:
        platforms = ["native_pod", "substrate", "agent_sandbox"]
        modes = ["reference", "idle"]
        combos = expected_cell_ids(platforms, modes)
        self.assertEqual(len(combos), 6)
        self.assertEqual(combos[0], "native_pod_reference_s1")
        self.assertEqual(combos[-1], "agent_sandbox_idle_s1")


class MatrixScriptGateTests(unittest.TestCase):
    def test_validation_phase_refuses_multiple_repeats(self) -> None:
        import os
        import subprocess

        root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root)
        env["REQUIRE_PRESERVE"] = "0"
        proc = subprocess.run(
            ["bash", str(root / "benchmark/scripts/run_controlled_matrix.sh"), "validation", "2"],
            cwd=str(root),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("validation phase forbids REPEATS>1", proc.stderr)

    def test_pilot_refuses_without_gate_report(self) -> None:
        import os
        import subprocess

        root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root)
        env["APPROVE_REPEATS"] = "1"
        env["REQUIRE_PRESERVE"] = "0"
        env.pop("VALIDATION_GATE_REPORT", None)
        proc = subprocess.run(
            ["bash", str(root / "benchmark/scripts/run_controlled_matrix.sh"), "pilot", "2"],
            cwd=str(root),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("VALIDATION_GATE_REPORT", proc.stderr)


class GateTests(unittest.TestCase):
    def test_gate_requires_ten_cell_pass_and_matching_provenance(self) -> None:
        platforms = ["native_pod", "substrate", "agent_sandbox"]
        modes = ["reference", "idle"]
        cells = []
        for cell in expected_cell_ids(platforms, modes):
            cells.append(
                {
                    "cell": cell,
                    "verdict": "PASS",
                    "exit_code": 0,
                    "run_dir": f"/tmp/{cell}",
                }
            )
        gate = {
            "schema": "scenario_a_validation_gate_v1",
            "gate_pass": True,
            "full_campaign_gate": False,
            "git_sha": "abc123",
            "image": "img@sha256:1",
            "config": "benchmark/configs/scenario_a_ghcr_status_api.yaml",
            "config_sha256": "cfghash",
            "platforms": platforms,
            "modes": modes,
            "expected_cell_count": 6,
            "cells": cells,
            "environment": {"hostname": "host-a", "kubeconfig": "/tmp/kube"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "validation_gate.json"
            path.write_text(json.dumps(gate))
            ok = verify_validation_gate(
                path,
                git_sha="abc123",
                image="img@sha256:1",
                config_path="benchmark/configs/scenario_a_ghcr_status_api.yaml",
                config_digest="cfghash",
                platforms=platforms,
                modes=modes,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
            )
            self.assertTrue(ok.ok, ok.reasons)

            bad = verify_validation_gate(
                path,
                git_sha="different",
                image="img@sha256:1",
                config_path="benchmark/configs/scenario_a_ghcr_status_api.yaml",
                config_digest="cfghash",
                platforms=platforms,
                modes=modes,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
            )
            self.assertFalse(bad.ok)
            self.assertTrue(any("git_sha_mismatch" in r for r in bad.reasons))

            gate["cells"][0]["verdict"] = "BLOCKED"
            gate["gate_pass"] = False
            path.write_text(json.dumps(gate))
            incomplete = verify_validation_gate(
                path,
                git_sha="abc123",
                image="img@sha256:1",
                config_path="benchmark/configs/scenario_a_ghcr_status_api.yaml",
                config_digest="cfghash",
                platforms=platforms,
                modes=modes,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
            )
            self.assertFalse(incomplete.ok)
            self.assertTrue(any("cell_not_pass" in r for r in incomplete.reasons))

    def test_partial_gate_does_not_authorize_full_campaign(self) -> None:
        partial_platforms = ["native_pod", "substrate"]
        modes = list(FULL_CAMPAIGN_MODES)
        cells = [
            {
                "cell": cell,
                "verdict": "PASS",
                "exit_code": 0,
                "run_dir": f"/tmp/{cell}",
            }
            for cell in expected_cell_ids(partial_platforms, modes)
        ]
        gate = {
            "schema": "scenario_a_validation_gate_v1",
            "gate_pass": True,
            "full_campaign_gate": False,
            "git_sha": "abc123",
            "image": "img@sha256:1",
            "config": "cfg",
            "config_sha256": "cfghash",
            "platforms": partial_platforms,
            "modes": modes,
            "expected_cell_count": 4,
            "cells": cells,
            "environment": {"hostname": "host-a", "kubeconfig": "/tmp/kube"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "validation_gate.json"
            path.write_text(json.dumps(gate))
            # Partial validation against its own scope is fine.
            partial_ok = verify_validation_gate(
                path,
                git_sha="abc123",
                image="img@sha256:1",
                config_path="cfg",
                config_digest="cfghash",
                platforms=partial_platforms,
                modes=modes,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
                require_full_campaign=False,
            )
            self.assertTrue(partial_ok.ok, partial_ok.reasons)
            # Full repeated campaign must reject this subset gate.
            full = verify_validation_gate(
                path,
                git_sha="abc123",
                image="img@sha256:1",
                config_path="cfg",
                config_digest="cfghash",
                platforms=FULL_CAMPAIGN_PLATFORMS,
                modes=FULL_CAMPAIGN_MODES,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
                require_full_campaign=True,
            )
            self.assertFalse(full.ok)
            self.assertTrue(
                any("full_campaign_platforms_required" in r for r in full.reasons)
                or any("missing_cell:opensandbox_" in r for r in full.reasons)
            )
            self.assertEqual(len(full.expected_cells), 10)

    def test_full_campaign_gate_requires_five_platforms(self) -> None:
        cells = [
            {
                "cell": cell,
                "verdict": "PASS",
                "exit_code": 0,
                "run_dir": f"/tmp/{cell}",
            }
            for cell in expected_cell_ids(FULL_CAMPAIGN_PLATFORMS, FULL_CAMPAIGN_MODES)
        ]
        gate = {
            "schema": "scenario_a_validation_gate_v1",
            "gate_pass": True,
            "full_campaign_gate": True,
            "git_sha": "abc123",
            "image": "img@sha256:1",
            "config": "cfg",
            "config_sha256": "cfghash",
            "platforms": list(FULL_CAMPAIGN_PLATFORMS),
            "modes": list(FULL_CAMPAIGN_MODES),
            "expected_cell_count": 10,
            "cells": cells,
            "environment": {"hostname": "host-a", "kubeconfig": "/tmp/kube"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "validation_gate.json"
            path.write_text(json.dumps(gate))
            ok = verify_validation_gate(
                path,
                git_sha="abc123",
                image="img@sha256:1",
                config_path="cfg",
                config_digest="cfghash",
                platforms=FULL_CAMPAIGN_PLATFORMS,
                modes=FULL_CAMPAIGN_MODES,
                environment={"hostname": "host-a", "kubeconfig": "/tmp/kube"},
                require_full_campaign=True,
            )
            self.assertTrue(ok.ok, ok.reasons)

    def test_build_gate_document_from_matrix_report(self) -> None:
        report = {
            "gate_pass": True,
            "campaign": "c1",
            "finished_utc": "2026-01-01T00:00:00Z",
            "runs": [
                {
                    "run_dir": "/tmp/native_pod_reference_s1",
                    "exit_code": 0,
                    "acceptance": {"verdict": "PASS"},
                }
            ],
        }
        doc = build_validation_gate_document(
            matrix_report=report,
            matrix_meta={"hostname": "h", "kubeconfig": "k"},
            git_sha="g",
            image="i",
            config_path="c",
            config_digest="d",
            platforms=["native_pod"],
            modes=["reference"],
            environment={"hostname": "h", "kubeconfig": "k"},
        )
        self.assertEqual(doc["schema"], "scenario_a_validation_gate_v1")
        self.assertEqual(doc["cells"][0]["cell"], "native_pod_reference_s1")
        self.assertFalse(doc["full_campaign_gate"])


if __name__ == "__main__":
    unittest.main()
