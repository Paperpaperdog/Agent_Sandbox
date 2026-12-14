# Scenario A five-platform readiness (updated 14 December 2026)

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

## Readiness matrix

| Platform | Adapter | Offline tests | GHCR / Status API | Reclaim contract | Live validated | Blockers / owners |
| --- | --- | --- | --- | --- | --- | --- |
| native_pod | yes | yes | yes | tri-state pod cgroup | **PASS** ref+idle | Preserve historical only |
| substrate | yes | yes (incl. sh actor probe) | yes | actor Gone + actor dir; worker cgroup ≠ actor | **PASS** ref+idle | Actor-leaf probe opt-in; disclose worker-pod accounting |
| agent_sandbox | yes | yes | yes (shim) | Pod NotFound ≠ physical | **No** | Live AS ref+idle on same VM cluster/config/image |
| opensandbox_batch | yes | yes (+ pause/pod-cgroup) | yes | BatchSandbox CR + pods + cgroup | **No** | Live 1×ref/1×idle; confirm passive idle |
| opensandbox_fast | yes | yes | yes (template verify) | CR Gone + **host FC reclaim** (pending → BLOCKED) | **No** | Natalia host probe; bare-metal stratum; exact template |

## Validation procedure (remaining)

1. Agent Sandbox VM-stratum ref+idle on frozen YAML / digest / clean `GIT_SHA`.
2. OpenSandbox Batch VM-stratum ref+idle; verify no SDK reconnect during idle.
3. Fast bare-metal template build + ref/idle; reclaim remains BLOCKED until host probe.
4. Substrate `explicit_suspend_resume` as a separate mechanism experiment.
5. Eight-cell VM + two-cell bare-metal validation → aggregate gate → only then
   consider `APPROVE_REPEATS` (still requires explicit authorization).
6. Do not weaken acceptance; do not pool VM and bare-metal performance.

## Natalia coordination checklist

See [`scenario_a_opensandbox_natalia_coordination_2026-12-14.md`](scenario_a_opensandbox_natalia_coordination_2026-12-14.md).

- [x] Passive idle reconnect refusal (integration branch)
- [x] Batch pod-cgroup preference interface
- [ ] Fast host Firecracker reclaim probe implementation
- [ ] Confirm whether further Batch/Fast adapter edits are in flight on her branch

## Provenance caveat

GHCR rebuild is **not** AR-canonical equivalent; keep
`ghcr_public_rebuilt_status_api_v1` labeling on all platforms. Record Substrate
source pin (`SUBSTRATE_EXPECTED_COMMIT` / `.state/substrate-commit.txt`), not
`kubectl-ate version`.
