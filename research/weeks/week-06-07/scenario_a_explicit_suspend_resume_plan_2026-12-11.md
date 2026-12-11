# Explicit Suspend/Resume mechanism experiment (11 December 2026)

**Not native-idle.** Keep all artifacts and tables separate from the four-cell
PASS campaign (`matrix_20261211T150845Z`).

## Goal

Measure Substrate **client-explicit** SuspendActor / ResumeActor with the same
GHCR django-11099 workload and cumulative checkpoints:

- State preservation across three suspend gaps
- Idle resource samples while suspended vs running (worker-pod boundary)
- Suspension latency (`sandbox_suspended.duration` / adapter return)
- Resume latency (`sandbox_resumed.duration_s`) — only valid when SUSPENDED→RUNNING
  was observed

## How to run (authorized reservation only)

```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
export GIT_SHA=$(git rev-parse HEAD)
export PRESERVE_DIR=$HOME/Agent_Sandbox/research/weeks/week-06-07/artifacts/scenario_a_explicit_suspend_resume_$(date -u +%Y%m%dT%H%M%SZ)
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml   # read-only pin
./benchmark/scripts/run_explicit_suspend_resume.sh
```

Uses `python -m benchmark.run --platform substrate --mode explicit_suspend_resume`
without modifying the frozen YAML.

## Acceptance

`evaluate_events(..., mode="explicit_suspend_resume")` requires:

- Same four-cycle completed_steps `[4,8,12,15]`
- ≥7 verifies (post-replay + post-gap)
- Exactly 3 `sandbox_suspended` and 3 `sandbox_resumed` events
- Trace verify + cleanup evidence as usual

## Labeling

| Field | Value |
| --- | --- |
| `experiment_kind` | `explicit_suspend_resume` |
| `mode` | `explicit_suspend_resume` |
| Native-idle tables | **exclude** |
| `post_idle_*` as resume latency | Only if paired with observed SUSPENDED→RUNNING |
