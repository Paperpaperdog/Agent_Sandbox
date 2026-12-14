# Scenario A measurement contract (controlled experiments)

**Original scope:** Path C regen django-11099, label `not_digest_verified`.  
**Current shared-campaign status:** the status-API derivative is pinned in [`benchmark/configs/scenario_a_ghcr_status_api.yaml`](../../../benchmark/configs/scenario_a_ghcr_status_api.yaml). It remains a regenerated artifact, not equivalent to the blocked canonical Artifact Registry image. Native Pod and Substrate reference/idle cells passed live validation (Dec 11 / Dec 13). Agent Sandbox and OpenSandbox Batch passed on OAR `4385937` (Dec 14). VM eight-cell on tip `ea1e753` completed as `PASS_WITH_BATCH_RETRY` (Batch API-key env scrub mid-campaign; retry PASS). The original single-matrix `vm_stratum_gate` for stamp `…T150902Z` remains **false** — do not retroactively mark it PASS. OpenSandbox Fast host probes landed on top of `0abba21`/`d0a8072` in commit **`fd001a9`** without modifying `scenario_a_ghcr_status_api.yaml`, and passed live bare-metal `reference` + `idle` validation on OAR `4386202` (`bare_metal_stratum_gate.json` `gate_pass: true`) using the minimal `+netcat-openbsd` derivative `12fbe34d…` because `fsb-sandboxtemplate-builder:release-1.2.0` rejects `6103c724…` with `SANDBOX_STARTUP_FAILED nc_missing` (see [`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](scenario_a_fast_baremetal_validation_analysis_2026-12-14.md)). Cross-stratum digest/SHA alignment is required before authorizing an aggregate gate or `APPROVE_REPEATS`.

### Workload placement (VM stratum)

All four VM platforms must run on the **same intended worker** (`SCENARIO_A_WORKLOAD_NODE`, default = first Ready non-control-plane node). Adapters inject `nodeSelector: kubernetes.io/hostname=<worker>` (Substrate via WorkerPool `template.spec`) and **fail closed** if the observed node differs.

**Dec 14 placement asymmetry (historical, disclosed):** on OAR `4385937`, Native Pod / Substrate / Agent Sandbox idle samples ran on worker `virtual-158-28-2`, while OpenSandbox Batch ran on control-plane `virtual-158-28-1`. Root cause: the default OpenSandbox BatchSandbox template embeds `tolerations: [{operator: Exists}]`, allowing Batch pods onto the tainted control-plane; Batch was also **Burstable** (requests unset / below limits) vs Guaranteed NP/AS. That cross-node difference can bias latency and cgroup resource integrals — do not pool Batch Dec 14 numbers with worker-placed NP/AS/Substrate as homogeneous. Preflight `placement_preflight.py --apply-batch-template` overlays a worker-pinned template without the Exists toleration; Batch acquire now sets `resource_requests` equal to limits (Guaranteed) without changing the frozen cpu/memory contract values.

## Frozen workload contract (do not change for this campaign)

| Field | Value |
| --- | --- |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Replay | 15 steps, four-cycle ranges 1–4 / 5–8 / 9–12 / 13–15 |
| Idle gap | 243 s (native idle policy; transport pause only) |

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

Do **not** mix explicit suspend/resume with native-idle measurements.

## Environment strata (do not pool)

| Stratum | Platforms | Gate |
| --- | --- | --- |
| VM (EnOSlib paradoxe VMs) | Native Pod, Substrate, Agent Sandbox, OpenSandbox Batch | 8 reference/idle PASS cells |
| Bare-metal (KVM/Firecracker/XFS) | OpenSandbox Fast | 2 reference/idle PASS cells |

**Aggregate campaign gate** requires both stratum gates with identical committed Git SHA, image digest, config SHA-256, trace SHA-256, idle duration, verification semantics, valid environment provenance (`stratum_host_class`), complete unique cells, PASS verdicts, and durable primary artifact preservation. Reject incomplete, duplicated, stale, mismatched, FAIL, BLOCKED, or missing-evidence gates. Do not enable `APPROVE_REPEATS` until the aggregate gate passes.

Schemas: `scenario_a_stratum_validation_gate_v1`, `scenario_a_aggregate_campaign_gate_v1`.

## Clocks

- All elapsed durations (`measured_seconds`, phase `duration_s`, follow-up components) use **`time.monotonic`**.
- Wall/`time.time` values are correlation timestamps only (`t_wall`).

## Idle observation

During each idle window the driver passively records:

- Lifecycle snapshots (`observe_lifecycle`): Pod/Actor state, UIDs, worker bindings, native policy flags
- Resource samples from **host-side** counters where available (CPU `usage_usec`, `memory.current`), integrated to **CPU-seconds** and **memory GiB-seconds**
- No workload HTTP/status polls; OpenSandbox must not reconnect SDK transport while paused

### Accounting boundaries (not interchangeable)

| Platform | Primary campaign boundary | Notes |
| --- | --- | --- |
| Native Pod | pod cgroup (`cgroup_v2_ssh`) | Guaranteed QoS workload pod |
| Substrate | worker-pod cgroup (`worker_pod_cgroup_v2_ssh`) | Not actor-isolated; actor-leaf probe is **opt-in** (`SUBSTRATE_ACTOR_CGROUP_PROBE`) diagnostic only |
| Agent Sandbox | sandbox/pod cgroup (`cgroup_v2_ssh`) | Guaranteed QoS workload pod; live validated on OAR `4385937` |
| OpenSandbox Batch | Batch pod cgroup preferred (`opensandbox_batch_pod_cgroup_v2_ssh`); lifecycle via K8s CR/Pod (no SDK reconnect while paused) | SDK guest `%` integral is estimate-only |
| OpenSandbox Fast | host Firecracker observation (`opensandbox_fast_firecracker_cgroup_v2_ssh` or `opensandbox_fast_firecracker_proc_ssh`, `estimate=False`); passive K8s CR + host VM lifecycle | Live validated on bare-metal OAR `4386202` (`fd001a9`, `+nc` derivative `12fbe34d…`); SDK guest estimate is non-idle fallback only; do not pool with VM stratum |

`kubectl top` / Metrics API absence is recorded as `unavailable_reason`; Substrate uses `kubectl-ate top worker` for status plus worker-pod cgroup counters.

## Verification

- Host-side cumulative filesystem/regex checks retained
- Live runs add **in-sandbox** `ASCIIUsernameValidator` checks via exec/runsc
- Path status distinguishes `missing` vs `transport_failure`

## Cleanup

`release_with_reclaim` records logical deletion and physical reclaim evidence (Pod Gone + cgroup absent; Actor Gone + actor dir absent; Batch CR+pods+cgroup; Fast CR Gone **plus** host Firecracker process + dedicated cgroup absence — verified live in `fd001a9`, staying `BLOCKED` if host identity was not observed pre-delete or SSH fails). Primary failures are preserved if cleanup also fails. Each CLI invocation uses a **unique** result directory (refuses overwrite). Failed preserve must exit non-zero and must not authorize repeats.

## Provenance

- Record committed Git SHA with a clean tree for live campaign code.
- Record Substrate source pin via `SUBSTRATE_EXPECTED_COMMIT` / `.state/substrate-commit.txt` (not `kubectl-ate version`).
- Keep `benchmark/configs/runtime.env` local and gitignored.
- Python lock: `benchmark/PYTHON_VERSION.txt` + `benchmark/requirements.txt`.

## Controlled run matrix (P1; current shared campaign)

Same pinned image/config; **stratum-aware**; **no platform overlap**:

**VM stratum**

1. Native Pod reference / idle  
2. Substrate reference / idle  
3. SIGs Agent Sandbox reference / idle  
4. OpenSandbox Batch reference / idle  

**Bare-metal stratum**

5. OpenSandbox Fast reference / idle  

After both stratum gates and the aggregate gate pass, use five independent sessions per cell for the planned initial campaign. Keep `explicit_suspend_resume` as a separate Substrate mechanism experiment. Defer Scenarios B and C.
