# Scenario A five-platform readiness (updated 14 December 2026, post AS/Batch)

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

## Readiness matrix

| Platform | Adapter | Offline tests | GHCR / Status API | Reclaim contract | Live validated | Blockers / owners |
| --- | --- | --- | --- | --- | --- | --- |
| native_pod | yes | yes | yes | tri-state pod cgroup | **PASS** ref+idle | Preserve historical only |
| substrate | yes | yes (incl. sh actor probe) | yes | actor Gone + actor dir; worker cgroup ≠ actor | **PASS** ref+idle | Actor-leaf probe opt-in; disclose worker-pod accounting |
| agent_sandbox | yes | yes | yes (shim) | Pod NotFound ≠ physical | **PASS** ref+idle (OAR `4385937`) | Include in eight-cell VM matrix; capacity preflight required when OS co-located |
| opensandbox_batch | yes | yes (+ pause/pod-cgroup) | yes | BatchSandbox CR + pods + cgroup | **PASS** ref+idle (OAR `4385937`) | Install defaults: gateway×1 / 512Mi requests; confirm passive idle |
| opensandbox_fast | yes | yes | yes (template verify) | CR Gone + **host FC reclaim** (pending → BLOCKED) | **No** | Natalia host probe; bare-metal stratum; exact template |

## Validation procedure (remaining)

1. ~~Agent Sandbox VM-stratum ref+idle~~ **done** (Dec 14).
2. ~~OpenSandbox Batch VM-stratum ref+idle~~ **done** (Dec 14; passive idle OK).
3. ~~Eight-cell VM stratum on `ea1e753`~~ **done with Batch retry** (`PASS_WITH_BATCH_RETRY`).
   Optional follow-up: one unbroken eight-cell matrix after `runtime.env` key hygiene
   (still requires explicit authorization).
4. Fast bare-metal template build + ref/idle; reclaim remains BLOCKED until host probe.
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
- [ ] Fast host Firecracker reclaim probe implementation
- [ ] Confirm whether further Batch/Fast adapter edits are in flight on her branch

## Provenance caveat

GHCR rebuild is **not** AR-canonical equivalent; keep
`ghcr_public_rebuilt_status_api_v1` labeling on all platforms. Record Substrate
source pin (`SUBSTRATE_EXPECTED_COMMIT` / `.state/substrate-commit.txt`), not
`kubectl-ate version`. Dec 14 config SHA `ed498424…` differs from Dec 11/13
`2ad3a8b3…` only by `disk: 2Gi` + OpenSandbox platform blocks — frozen workload
image/trace/steps/idle unchanged.
