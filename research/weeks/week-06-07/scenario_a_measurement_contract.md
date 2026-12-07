# Scenario A measurement contract (controlled experiments)

**Effective from:** commit implementing P0 protocol corrections (post-`9bdf956`)  
**Workload:** Path C regen django-11099, label `not_digest_verified` until AR digest access is approved.

## Experiment kinds

| Kind | CLI `--mode` | Behavior |
| --- | --- | --- |
| Reference | `reference` | Four cycles, 0 s extra idle |
| Native idle policy | `idle` | Three 243 s gaps; **pause** client transport only; **no** pre-verify resume/warm-up |
| Explicit suspend/resume | `explicit_suspend_resume` | Substrate-only mechanism experiment; `suspend`/`resume` actor APIs |

Native-idle must not call `resume_transport` before the first post-idle interaction. Follow-up latency is measured from that first interaction and includes proxy establishment, health, and any wake-up overhead (`post_idle_transport`, `post_idle_followup_total`).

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

## Controlled run matrix (P1)

Same reservation / matched cluster; **no platform overlap**:

1. Native Pod reference  
2. Native Pod idle  
3. Substrate reference  
4. Substrate idle  

One validation run each → gates → five independent sessions each.
