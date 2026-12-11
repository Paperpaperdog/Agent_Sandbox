"""Substrate idle / explicit-suspend diagnostic driver (not Scenario A campaign).

Arms:
  A — minimal lifecycle snaps during idle (no 5s poll storm)
  B — Scenario-A-like 5s lifecycle + resource samples
  C — explicit SuspendActor/ResumeActor positive control

Requires pre-idle checkpoint (replay 1-4 + verify), post-idle verification,
lifecycle assertions, cleanup validation, and durable PRESERVE_DIR writes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from benchmark.adapters.base import LogicalHandle
from benchmark.adapters.substrate import SubstrateAdapter
from benchmark.verifiers import django_11099 as verifier


ROOT = Path(__file__).resolve().parents[2]


def _utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_json(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


def _wait_job(adapter: SubstrateAdapter, handle: LogicalHandle, job: Any, deadline_s: float = 600.0) -> Dict[str, Any]:
    t0 = time.monotonic()
    while time.monotonic() - t0 < deadline_s:
        st = adapter.status(handle, job)
        status = str(st.get("status") or "").upper()
        if status in {"SUCCEEDED", "SUCCESS", "COMPLETED", "FAILED", "ERROR"}:
            return st
        if "exit_code" in st and "completed_step" in st:
            return st
        time.sleep(2.0)
    raise TimeoutError("replay status timeout")


def _assert_lifecycle(life: Dict[str, Any], expect_substr: str, tag: str) -> None:
    state = str(life.get("state") or "")
    if expect_substr not in state:
        raise AssertionError(f"{tag}: expected state containing {expect_substr!r}, got {state!r}")


def run_arm(
    *,
    arm: str,
    adapter: SubstrateAdapter,
    cfg: Dict[str, Any],
    preserve: Path,
    idle_short: float,
    idle_long: float,
) -> Dict[str, Any]:
    wl = cfg.get("workload") or {}
    image = str(wl["image"])
    expected_trace = str(wl.get("trace_sha256") or "")
    handle: Optional[LogicalHandle] = None
    report: Dict[str, Any] = {
        "arm": arm,
        "started_utc": _utc(),
        "image": image,
        "expected_trace_sha256": expected_trace,
        "accounting_note": (
            "Primary resource samples use worker_pod_cgroup_v2_ssh; "
            "not isolated actor consumption. See scenario_a_substrate_accounting_2026-12-11.md"
        ),
        "observations": [],
        "assertions": [],
        "ok": False,
    }

    def snap(tag: str, *, resources: bool) -> Dict[str, Any]:
        assert handle is not None
        life = adapter.observe_lifecycle(handle)
        sample = adapter.sample_resources(handle) if resources else {"skipped": True}
        row = {"tag": tag, "t_wall": _utc(), "t_mono": time.monotonic(), "lifecycle": life, "resources": sample}
        report["observations"].append(row)
        return row

    def note(msg: str) -> None:
        report["assertions"].append({"t_wall": _utc(), "msg": msg})

    try:
        handle = adapter.acquire(
            {
                "image": image,
                "trace_sha256": expected_trace,
                "resources": cfg.get("resources") or {},
                "container_command": wl.get("container_command"),
            }
        )
        report["actor"] = handle.meta.get("actor")
        report["actor_uid"] = handle.meta.get("actor_uid")
        report["native_idle_policy"] = handle.meta.get("native_idle_policy")
        report["resource_accounting_boundary"] = handle.meta.get("resource_accounting_boundary")

        # Pre-idle checkpoint: replay steps 1-4 and verify.
        health0 = adapter.health(handle)
        report["health_pre"] = health0
        if expected_trace:
            trace = adapter.verify_trace_sha256(handle, expected_trace)
            report["trace_verify_pre"] = trace
            if not trace.get("ok"):
                raise RuntimeError(f"pre-idle trace verify failed: {trace}")
        job = adapter.execute_range(handle, 1, 4)
        terminal = _wait_job(adapter, handle, job)
        report["replay_1_4_terminal"] = terminal
        exit_code = int(terminal.get("exit_code", -1))
        completed = int(terminal.get("completed_step", -1))
        if exit_code != 0 or completed != 4:
            raise RuntimeError(f"pre-idle replay failed exit={exit_code} completed={completed}")
        fs = adapter.read_workspace(handle)
        health = adapter.health(handle)
        last = int(health.get("last_completed_step") or completed)
        results = verifier.evaluate_checkpoint(1, fs, last_completed_step=last)
        report["verify_cycle_1"] = {
            "ok": verifier.all_passed(results),
            "results": verifier.results_to_jsonable(results),
            "health": health,
        }
        if not report["verify_cycle_1"]["ok"]:
            raise RuntimeError(f"pre-idle checkpoint verify failed: {report['verify_cycle_1']}")
        note("pre_idle_checkpoint_ok")
        snap("pre_idle", resources=True)
        _assert_lifecycle(report["observations"][-1]["lifecycle"], "RUNNING", "pre_idle")

        adapter.pause_transport()
        note("transport_paused")

        if arm == "C":
            t_sus0 = time.monotonic()
            sus = adapter.suspend_sandbox(handle)
            sus_dur = time.monotonic() - t_sus0
            report["suspend"] = {"detail": sus, "latency_s": sus_dur}
            row = snap("after_explicit_suspend", resources=False)
            _assert_lifecycle(row["lifecycle"], "SUSPENDED", "after_suspend")
            note("explicit_suspend_ok")
            # Idle while suspended (short) with sparse observation.
            time.sleep(min(30.0, idle_short))
            snap("suspended_idle_end", resources=False)
            t_res0 = time.monotonic()
            res = adapter.resume_sandbox(handle)
            res_dur = time.monotonic() - t_res0
            ensure = adapter.ensure_transport(handle)
            report["resume"] = {"detail": res, "latency_s": res_dur, "ensure_transport": ensure}
            row = snap("after_explicit_resume", resources=True)
            _assert_lifecycle(row["lifecycle"], "RUNNING", "after_resume")
            note("explicit_resume_ok")
        elif arm == "A":
            snap("t0_after_pause", resources=False)
            time.sleep(idle_short / 2.0)
            snap("mid_short", resources=False)
            time.sleep(idle_short / 2.0)
            snap("end_short", resources=False)
            time.sleep(idle_long)
            snap("end_long", resources=False)
            for obs in report["observations"]:
                if obs["tag"].startswith(("t0_", "mid_", "end_")):
                    _assert_lifecycle(obs["lifecycle"], "RUNNING", obs["tag"])
            note("arm_A_remained_RUNNING")
        elif arm == "B":
            deadline = time.monotonic() + idle_short
            snap("t0_after_pause", resources=True)
            while time.monotonic() < deadline:
                time.sleep(5.0)
                snap("poll", resources=True)
            snap("end_short", resources=True)
            for obs in report["observations"]:
                if obs["tag"] in {"t0_after_pause", "poll", "end_short"}:
                    _assert_lifecycle(obs["lifecycle"], "RUNNING", obs["tag"])
            note("arm_B_remained_RUNNING")
        else:
            raise ValueError(f"unknown arm {arm}")

        # Post-idle: restore transport and re-verify checkpoint 1.
        ensure = adapter.ensure_transport(handle)
        report["post_idle_transport"] = ensure
        fs2 = adapter.read_workspace(handle)
        health2 = adapter.health(handle)
        last2 = int(health2.get("last_completed_step") or 4)
        results2 = verifier.evaluate_checkpoint(1, fs2, last_completed_step=last2)
        report["verify_cycle_1_post_idle"] = {
            "ok": verifier.all_passed(results2),
            "results": verifier.results_to_jsonable(results2),
            "health": health2,
        }
        if not report["verify_cycle_1_post_idle"]["ok"]:
            raise RuntimeError(f"post-idle checkpoint verify failed: {report['verify_cycle_1_post_idle']}")
        note("post_idle_checkpoint_ok")

        # One more replay step range to confirm continuity (5-8).
        job2 = adapter.execute_range(handle, 5, 8)
        terminal2 = _wait_job(adapter, handle, job2)
        report["replay_5_8_terminal"] = terminal2
        if int(terminal2.get("exit_code", -1)) != 0 or int(terminal2.get("completed_step", -1)) != 8:
            raise RuntimeError(f"post-idle continuity replay failed: {terminal2}")
        note("post_idle_continuity_ok")
        report["ok"] = True
    except Exception as exc:  # noqa: BLE001
        report["ok"] = False
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
    finally:
        if handle is not None:
            try:
                cleanup = adapter.release_with_reclaim(handle)
                report["cleanup"] = cleanup
                if not cleanup.get("logical_deleted"):
                    report["cleanup_assertion"] = "FAIL_logical_not_deleted"
                    report["ok"] = False
                elif cleanup.get("physically_reclaimed") is not True:
                    report["cleanup_assertion"] = "WARN_physical_reclaim_not_true"
                    # Hard-fail diagnostics when physical reclaim unknown/false.
                    report["ok"] = False
                else:
                    report["cleanup_assertion"] = "PASS"
                    note("cleanup_ok")
            except Exception as cleanup_exc:  # noqa: BLE001
                report["cleanup"] = {"error": str(cleanup_exc)}
                report["cleanup_assertion"] = "FAIL_exception"
                report["ok"] = False
        report["finished_utc"] = _utc()
        out = preserve / f"arm_{arm}" / "report.json"
        _write_json(out, report)
        print(json.dumps({"arm": arm, "ok": report["ok"], "report": str(out)}))
    return report


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arm", required=True, choices=("A", "B", "C"))
    p.add_argument("--config", default=str(ROOT / "benchmark/configs/scenario_a_ghcr_status_api.yaml"))
    p.add_argument("--preserve-dir", required=True)
    p.add_argument("--idle-short", type=float, default=243.0)
    p.add_argument("--idle-long", type=float, default=600.0)
    p.add_argument("--kubeconfig", default=os.environ.get("KUBECONFIG"))
    args = p.parse_args(argv)

    preserve = Path(args.preserve_dir)
    preserve.mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load(Path(args.config).read_text()) or {}
    wl = cfg.get("workload") or {}
    adapter = SubstrateAdapter(
        image=str(wl.get("image") or ""),
        digest_label=str(wl.get("provenance_label") or cfg.get("provenance_label") or "diag"),
        kubeconfig=args.kubeconfig,
        allow_auto_resume_sandbox=False,
        atespace=str(((cfg.get("platform") or {}).get("substrate") or {}).get("atespace") or "scenario-a-sweperf"),
    )
    report = run_arm(
        arm=args.arm,
        adapter=adapter,
        cfg=cfg,
        preserve=preserve,
        idle_short=args.idle_short,
        idle_long=args.idle_long,
    )
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
