# Agent_Sandbox

Grid'5000 tooling for sandbox-platform experiments.

| Path | Purpose |
|------|---------|
| [`deploy/`](./deploy) | **All** cluster bootstrap + four platform installers and tutorials |
| [`research/`](./research) | Research proposal, appendix, Week 4 materials, PoC records |

## Deploy layout

```
deploy/
  cluster-enoslib/    # EnOSlib VMs → Kubernetes
  cluster-baremetal/  # kadeploy bare metal → Kubernetes
  agent-sandbox/      # SIGs Agent Sandbox
  opensandbox/        # OpenSandbox Batch + Fast Sandbox (Firecracker)
  substrate/          # Agent Substrate
```

**Start here:** [`deploy/TUTORIAL.md`](./deploy/TUTORIAL.md)

| Platform | Tutorial |
|----------|----------|
| SIGs Agent Sandbox | [`deploy/agent-sandbox/TUTORIAL.md`](./deploy/agent-sandbox/TUTORIAL.md) |
| OpenSandbox Batch / Fast Sandbox | [`deploy/opensandbox/TUTORIAL.md`](./deploy/opensandbox/TUTORIAL.md) |
| Agent Substrate | [`deploy/substrate/TUTORIAL.md`](./deploy/substrate/TUTORIAL.md) |

## Current implementation priority — Scenario A (December 2026)

- [**Detailed Scenario A implementation and validation roadmap**](./research/weeks/week-06-07/scenario_a_implementation_plan.md) — updated after the `deploy/` reorganization (`c22c17f`): five-platform status and historical OpenSandbox PoC, migration audit (T0), pinned Django artifact and trace inspection, upstream reproduction, cumulative reference checks, shared driver, Native Pod/Substrate adapters, matched pilots, metrics, proposed repository structure, priorities, two-week schedule, Cursor brief and acceptance gates.
- [**Canonical selected Scenario A protocol (1 December 2026)**](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md) — one 15-step trace, four cycles, three 243 s idle gaps and native policy observation. This supersedes older Scenario A plans in the historical Week 4 snapshot below. Initial Native Pod and Substrate pilots are recorded with a regenerated, non-digest-equivalent image; matched multi-session evaluation and Agent Sandbox integration validation remain pending.

**Current benchmark status (14 December 2026):** All five Scenario A platform
adapters are implemented and validated under the shared freeze commit
`55a10e0cddec365694a1b29a03ebe07370225184` (`benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`,
`config_sha256: 9d490e45…`, unified `+netcat-openbsd` image `12fbe34d…`,
CPython `3.14.11`, `opensandbox==1.3.0`, 175/175 offline tests):
- **Bare-metal stratum (`kadeploy3` KVM/Firecracker/XFS) — frozen gate PASS:**
  OpenSandbox Fast (`release-1.2.0`, OAR `4386453`, `paradoxe-41`, exact
  `git_sha: 55a10e0…`, `use_server_proxy: true` in YAML) passed **2/2 PASS**
  (`preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json`,
  `gate_pass=true`, `stratum_complete=true`), following initial bare-metal PASS
  on OAR `4386202` (`fd001a9`). See [`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](./research/weeks/week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md).
- **VM stratum (EnOSlib `paradoxe` VMs):** Native Pod, Agent Substrate, SIGs
  Agent Sandbox, and OpenSandbox Batch all have live validation PASS evidence
  on `6103c724…` (Dec 11/13/14, including VM eight-cell `PASS_WITH_BATCH_RETRY`
  on OAR `4385937`); final unbroken 8-cell VM re-validation on frozen `55a10e0` +
  `12fbe34d…` is the remaining gate before `aggregate_campaign_gate_v1`.

Formal repeated runs (`APPROVE_REPEATS`) remain disabled until both frozen
stratum gates pass and `aggregate_campaign_gate_v1` is authorized.
Historical [OpenSandbox / Fast Sandbox PoC](./research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md)
remains functional evidence only, not a Scenario A measurement.

## Research

See [research/README.md](./research/README.md) for the Agent Sandbox Lifecycle Churn plan and the Week 4 historical materials.
Deployment code next to the proposal is a **dated snapshot** relative to the
canonical [Agent_Sandbox_Proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal) repo.