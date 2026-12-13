# Scenario A measurement contract (controlled experiments)

**Original scope:** Path C regen django-11099, label `not_digest_verified`.  
**Current shared-campaign status:** the status-API derivative is pinned in [`benchmark/configs/scenario_a_ghcr_status_api.yaml`](../../../benchmark/configs/scenario_a_ghcr_status_api.yaml). It remains a regenerated artifact, not equivalent to the blocked canonical Artifact Registry image. Native Pod and Substrate reference/idle cells passed live validation; Agent Sandbox and both OpenSandbox adapters remain pending.

## Experiment kinds

| Kind | CLI `--mode` | Behavior |
| --- | --- | --- |
| Reference | `reference` | Four cycles, 0 s extra idle |
| Native idle policy | `idle` | Three 243 s gaps; **pause** client transport only; **no** pre-verify resume/warm-up |
| Explicit suspend/resume | `explicit_suspend_resume` | Substrate-only mechanism experiment; `suspend`/`resume` actor APIs |

Native-idle must not call `resume_transport` before the first post-idle interaction. Keep these timing measures distinct:

- `post_idle_checkpoint_verification_latency`: idle end through transport wake and cumulative verification of the previous checkpoint; primary follow-up measure.
- `post_idle_followup_total`: work duration for transport ensure plus checkpoint verification.
- `post_idle_to_next_replay_completion`: composite from idle end through that verification and completion of the next replay.

## Clocks

- All elapsed durations (`measured_seconds`, phase `duration_s`, follow-up components) use **`time.monotonic`**.
- Wall/`time.time` values are correlation timestamps only (`t_wall`).

## Idle observation

During each idle window the driver passively records:

- Lifecycle snapshots (`observe_lifecycle`): Pod/Actor state, UIDs, worker bindings, native policy flags
- Resource samples from **cgroup v2** on the node (CPU `usage_usec`, `memory.current`), integrated to **CPU-seconds** and **memory GiB-seconds**
- No workload HTTP/status polls

`kubectl top` / Metrics API absence is recorded as `unavailable_reason`; Substrate uses `kubectl-ate top worker` for status plus worker-pod cgroup counters.

## Verification

- Host-side cumulative filesystem/regex checks retained
- Live runs add **in-sandbox** `ASCIIUsernameValidator` checks via exec/runsc
- Path status distinguishes `missing` vs `transport_failure`

## Cleanup

`release_with_reclaim` records logical deletion and physical reclaim evidence (Pod Gone + cgroup absent; Actor Gone + actor dir absent). Primary failures are preserved if cleanup also fails. Each CLI invocation uses a **unique** result directory (refuses overwrite).

## Controlled run matrix (P1; current shared campaign)

Same pinned image/config and matched cluster; **no platform overlap**:

1. Native Pod reference  
2. Native Pod idle  
3. Substrate reference  
4. Substrate idle
5. SIGs Agent Sandbox reference
6. SIGs Agent Sandbox idle
7. OpenSandbox Batch reference
8. OpenSandbox Batch idle
9. OpenSandbox Fast reference
10. OpenSandbox Fast idle

Run one validation session per cell first. Fast uses the bare-metal
KVM/Firecracker/XFS stratum and must not be pooled with the EnOSlib VM
three-platform cells without an explicit environment-stratum disclosure.
After all gates pass, use five independent sessions per cell for the planned
initial campaign. Keep `explicit_suspend_resume` as a separate Substrate
experiment.