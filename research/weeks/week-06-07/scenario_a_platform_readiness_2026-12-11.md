# Scenario A five-platform readiness (updated 14 December 2026, post Fast bare-metal PASS)

**Full gate platforms** (`benchmark/validation/gate.py` `FULL_CAMPAIGN_PLATFORMS`):
`native_pod`, `substrate`, `agent_sandbox`, `opensandbox_batch`, `opensandbox_fast`
× modes `reference` / `idle`.

**Stratum-aware gates (2026-12-14):**

| Stratum | Platforms | Required PASS cells |
| --- | --- | --- |
| VM | NP, Substrate, Agent Sandbox, OpenSandbox Batch | 8 |
| Bare-metal | OpenSandbox Fast | 2 |
| Aggregate | both strata, matching frozen contract | both complete |

Schemas: `scenario_a_stratum_validation_gate_v1`, `scenario_a_aggregate_campaign_gate_v1`.

**Historical live gate:** NP+Substrate 2×2 PASS on Dec 11 (OAR `4381822`) and Dec 13
(OAR `4385057`); `full_campaign_gate=false`. See
[`scenario_a_historical_four_cell_analysis_2026-12-14.md`](scenario_a_historical_four_cell_analysis_2026-12-14.md).

**New live gate (2026-12-14):** Agent Sandbox + OpenSandbox Batch 2×2 PASS on OAR
`4385937` after OpenSandbox capacity relief (git at run `2b5ec12`, evidence
`ae76682`+). See
[`scenario_a_as_batch_validation_analysis_2026-12-14.md`](scenario_a_as_batch_validation_analysis_2026-12-14.md).

**VM eight-cell on tip `ea1e753` (OAR `4385937`):** NP+Substrate+AS PASS in
`…T150902Z`; Batch ref FAIL (`MISSING_API_KEY` empty `runtime.env`); authorized
Batch retry `…T162349Z` PASS. Combined coverage **8/8 PASS** on one tip with
`PASS_WITH_BATCH_RETRY` (not a single unbroken `vm_stratum_gate`). See
[`scenario_a_vm_eight_cell_analysis_2026-12-14.md`](scenario_a_vm_eight_cell_analysis_2026-12-14.md).

**Bare-metal Fast validation (2026-12-14, initial OAR `4386202` + clean-SHA frozen OAR `4386453`):** OpenSandbox Fast
**2/2 PASS** (`reference` + `idle`) initially on `paradoxe-58/59` (`fd001a9`, pre-commit `ea1e753`) and **re-validated cleanly on exact frozen commit `55a10e0cddec365694a1b29a03ebe07370225184`** (`paradoxe-41`, OAR `4386453`, coherent `release-1.2.0` stack, CPython `3.14.11`, `opensandbox==1.3.0`, `scenario_a_ghcr_status_api_fast_nc_v1.yaml` `config_sha256=9d490e45…`, `use_server_proxy: true` in YAML) with passive CR+host lifecycle (`139` snapshots), host Firecracker process
CPU/memory (`opensandbox_fast_firecracker_proc_ssh`, coverage `1.0`), and
verified host physical reclaim (`physically_reclaimed=true`, `process_present=false`).
Preserved at [`preserve_fast_bm_frozen_20261214T180803Z/`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/) (`bare_metal_stratum_gate.json` `gate_pass=true`, `stratum_complete=true`). See
[`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](scenario_a_fast_baremetal_validation_analysis_2026-12-14.md).

## Readiness matrix

| Platform | Adapter | Offline tests | GHCR / Status API | Reclaim contract | Live validated | Blockers / owners |
| --- | --- | --- | --- | --- | --- | --- |
| native_pod | yes | yes | yes | tri-state pod cgroup | **PASS** ref+idle | Preserve historical only |
| substrate | yes | yes (incl. sh actor probe) | yes | actor Gone + actor dir; worker cgroup ≠ actor | **PASS** ref+idle | Actor-leaf probe opt-in; disclose worker-pod accounting |
| agent_sandbox | yes | yes | yes (shim) | Pod NotFound ≠ physical | **PASS** ref+idle (OAR `4385937`) | Include in eight-cell VM matrix; capacity preflight required when OS co-located |
| opensandbox_batch | yes | yes (+ pause/pod-cgroup) | yes | BatchSandbox CR + pods + cgroup | **PASS** ref+idle (OAR `4385937`) | Install defaults: gateway×1 / 512Mi requests; confirm passive idle |
| opensandbox_fast | yes (`fd001a9` / `55a10e0`) | yes (20/20 + 4 freeze tests OK) | yes (`12fbe34d…` `+nc` unified YAML `9d490e45…`) | CR Gone + host Firecracker process/cgroup/jail | **PASS** ref+idle (clean-SHA frozen OAR `4386453`, bare-metal) | Bare-metal stratum gate complete (`gate_pass=true`); awaiting frozen 8-cell VM gate on `55a10e0` |

## Validation procedure (remaining)

1. ~~Agent Sandbox VM-stratum ref+idle~~ **done** (Dec 14).
2. ~~OpenSandbox Batch VM-stratum ref+idle~~ **done** (Dec 14; passive idle OK).
3. ~~Eight-cell VM stratum on `ea1e753`~~ **done with Batch retry** (`PASS_WITH_BATCH_RETRY`).
   **Next:** one unbroken 8-cell VM matrix on frozen commit `55a10e0` + `scenario_a_ghcr_status_api_fast_nc_v1.yaml` (`9d490e45…`, `12fbe34d…`, CPython `3.14.11`).
4. ~~Fast bare-metal host probes + template build + clean-SHA frozen ref/idle~~ **done** (Dec 14, initial OAR `4386202` + clean-SHA frozen OAR `4386453` on `55a10e0` / `9d490e45…` / CPython `3.14.11`, `bare_metal_stratum_gate.json` `gate_pass=true`).
5. Substrate `explicit_suspend_resume` as a separate mechanism experiment.
6. After VM + bare-metal stratum gates → aggregate gate → only then consider
   `APPROVE_REPEATS` (still requires explicit authorization).
7. Do not weaken acceptance; do not pool VM and bare-metal performance; do not
   pool incompatible accounting boundaries.

## Natalia coordination checklist

See [`scenario_a_opensandbox_natalia_coordination_2026-12-14.md`](scenario_a_opensandbox_natalia_coordination_2026-12-14.md).

- [x] Passive idle reconnect refusal (integration branch)
- [x] Batch pod-cgroup preference interface
- [x] Live Batch ref+idle validation (Dec 14)
- [x] Fast passive CR+host lifecycle, host Firecracker CPU/memory, and tri-state physical reclaim (`fd001a9`, 20/20 offline tests OK)
- [x] Live Fast bare-metal ref+idle validation PASS (Dec 14, initial OAR `4386202` + clean-SHA frozen OAR `4386453` on `55a10e0`, `bare_metal_stratum_gate.json` `gate_pass=true`)
- [x] Joint freeze on `12fbe34d…` (`scenario_a_ghcr_status_api_fast_nc_v1.yaml`, `9d490e45…`, `55a10e0`, CPython `3.14.11`) and clean-SHA bare-metal stratum gate complete (`preserve_fast_bm_frozen_20261214T180803Z/`)
- [ ] Frozen 8-cell VM stratum gate (`vm_stratum_gate.json` on `55a10e0`) → build `aggregate_campaign_gate.json`

## Provenance caveat

GHCR rebuild is **not** AR-canonical equivalent; keep
`ghcr_public_rebuilt_status_api_v1` labeling on all platforms. Record Substrate
source pin (`SUBSTRATE_EXPECTED_COMMIT` / `.state/substrate-commit.txt`), not
`kubectl-ate version`. Dec 14 config SHA `ed498424…` differs from Dec 11/13
`2ad3a8b3…` only by `disk: 2Gi` + OpenSandbox platform blocks — frozen workload
image/trace/steps/idle unchanged.
