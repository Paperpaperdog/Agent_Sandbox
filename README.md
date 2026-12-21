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

**Current benchmark status (21 December 2026):** five adapters implemented; historical functional validation 10/10 PASS across two infrastructure strata. The benchmark README records 191/191 offline tests (not rerun for this documentation update).

- VM stratum: Native Pod, Agent Substrate, SIGs Agent Sandbox and OpenSandbox Batch, 8/8 PASS at `44228aa` (OAR 4386406).
- Bare-metal stratum: OpenSandbox Fast, 2/2 PASS at `55a10e0` (OAR 4386453).
- Shared frozen configuration: `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`, config hash `9d490e45…`, regenerated image `12fbe34d…`. Aggregate equivalence-aware gate PASS; historical functional evidence only.

**Current scope decision (Bingrui, 21 December):** next-stage work targets the four VM configurations on matched Grid'5000 infrastructure. Pause all new Fast runs; retain its adapter, config, artifacts and separate bare-metal evidence. Do not pool Fast with VM results. Revisit only after explicit scope agreement and a fair environment design.

**Next stage:** workload-independent driver, Measurement Contract v2 implementation and validation, additional trace onboarding and targeted pilots. Formal repeats remain disabled pending a revised four-platform gate, protocol review and authorization. Do not alter historical frozen experiments.

See [current engineering roadmap](research/weeks/week-08-10/current_engineering_roadmap.md) and [benchmark README](benchmark/README.md).

## Research

See [research/README.md](./research/README.md) for the Agent Sandbox Lifecycle Churn plan and the Week 4 historical materials.
Deployment code next to the proposal is a **dated snapshot** relative to the
canonical [Agent_Sandbox_Proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal) repo.