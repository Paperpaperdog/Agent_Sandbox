# Scenario A measurement contract (controlled experiments)

**Original scope:** Path C regen django-11099, label `not_digest_verified`.  
**Current shared-campaign status:** historical VM pin remains in [`benchmark/configs/scenario_a_ghcr_status_api.yaml`](../../../benchmark/configs/scenario_a_ghcr_status_api.yaml) (`6103c724…`, config `ed498424…`). The **frozen unified** config at shared commit **`55a10e0cddec365694a1b29a03ebe07370225184`** is [`benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`](../../../benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml) (`12fbe34d…` = `6103c724…` + `netcat-openbsd` only; config SHA `9d490e45…`; Fast `use_server_proxy: true`; CPython `3.14.11` + `opensandbox==1.3.0`; trace/steps/idle/resources unchanged — see [`scenario_a_final_campaign_image_verification_2026-12-14.md`](scenario_a_final_campaign_image_verification_2026-12-14.md)). Native Pod and Substrate passed Dec 11/13; AS+Batch and VM eight-cell `PASS_WITH_BATCH_RETRY` on OAR `4385937` (Dec 14; original `vm_stratum_gate` false). OpenSandbox Fast passed initial bare-metal validation on OAR `4386202` (`fd001a9`, pre-commit `ea1e753`) and **completed clean-SHA frozen bare-metal validation PASS** on OAR `4386453` (`paradoxe-41`, exact `git_sha=55a10e0…`, `config_sha256=9d490e45…`, `preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json` `gate_pass=true`; analysis [`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](scenario_a_fast_baremetal_validation_analysis_2026-12-14.md)). Aggregate gate now awaits only the unbroken frozen 8-cell VM stratum gate on `55a10e0`. Do not enable `APPROVE_REPEATS` without authorization.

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
