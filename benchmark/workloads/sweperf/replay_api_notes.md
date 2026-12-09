# SWE-perf replay API notes (from pinned upstream source)

Pinned source:
[`gke-labs/sweperf@c30c0d6`](https://github.com/gke-labs/sweperf/blob/c30c0d6d347d5715a48c543992f90363659fc6ef/generate-images/replay.py)

These notes describe the **engine contract**. They are not a substitute for
inspecting the actual `django-11099` `trace.json`.

The upstream `/status` response omits per-job `exit_code` and `completed_step`.
The separately published Scenario A derivative
(`ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`)
adds those existing in-memory result fields to terminal responses. The shared
benchmark config requires them and rejects nonzero exits or incomplete ranges.

## Endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/execute` (also `/`) | Body `{"start_step": int, "end_step": int}`. Validates bounds/contiguity; returns **202** with `job_id` and starts a background worker. |
| `GET` | `/status?job_id=` | Returns job `status` (`RUNNING` / `COMPLETED` / `FAILED`) and optional `execution_duration_ms`. **404** if unknown. |
| `GET` | `/status` or `/health` | Liveness: `status=UP`, `total_steps`, `last_completed_step`. |

## Progress / continuation semantics

- Trace commands load from `TRACE_PATH` / `AGENT_TRACE_PATH` / argv / default `/trace.json`.
- `last_completed_step` is kept **in memory** on the process (`ExecutionState`).
- A later chunk must start at `last_completed_step + 1`, or at `1` to reset.
- Concurrent second `/execute` while a job is active → **409 Conflict**.
- Command failures set `exit_code` but the worker still advances `completed_step` and continues the chunk unless an unhandled exception marks `FAILED`.
- `SWEPERF_DISABLE_INTERNAL_SLEEP=1` disables inter-command sleep / lognormal think-time.

## Execution environment inside the container

- Preferred cwd: `/testbed` when present.
- Commands are wrapped with conda `testbed` activation when conda init scripts exist.
- Shell: `/bin/bash -c` via `subprocess.run`.

## Implications for Scenario A

- Continuous reference (T4) must keep the same process/container for ranges `1–4`, `5–8`, `9–12`, `13–15` without relying on disk alone for progress.
- Native idle / Suspend-Resume experiments must treat in-memory `last_completed_step` loss as a first-class failure mode, separate from application file state.
- Do not invent the 15 django commands here; extract them from the digest-pinned image.