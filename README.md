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

## Current implementation priority — Weeks 6–7 (December 2026)

- [**Detailed Scenario A implementation and validation roadmap**](./research/weeks/week-06-07/scenario_a_implementation_plan.md) — updated after the `deploy/` reorganization (`c22c17f`): five-platform status and historical OpenSandbox PoC, migration audit (T0), pinned Django artifact and trace inspection, upstream reproduction, cumulative reference checks, shared driver, Native Pod/Substrate adapters, matched pilots, metrics, proposed repository structure, priorities, two-week schedule, Cursor brief and acceptance gates.
- [**Canonical selected Scenario A protocol (1 December 2026)**](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md) — one 15-step trace, four cycles, three 243 s idle gaps and native policy observation. This supersedes older Scenario A plans in the historical Week 4 snapshot below. Initial Native Pod and Substrate pilots are recorded with a regenerated, non-digest-equivalent image; matched multi-session evaluation and Agent Sandbox integration validation remain pending.

**Current benchmark status (9 December):** the shared Scenario A driver, cumulative verifier, resource/event recorder, and Native Pod/Substrate paths have recorded regenerated-image pilots. The Agent Sandbox adapter is now integrated into `benchmark/` and awaits a live run with the separately pinned GHCR trace variant. Historical [OpenSandbox / Fast Sandbox PoC](./research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md) is functional evidence, not a Scenario A measurement.

## Research

See [research/README.md](./research/README.md) for the Agent Sandbox Lifecycle Churn plan and the Week 4 historical materials.
Deployment code next to the proposal is a **dated snapshot** relative to the
canonical [Agent_Sandbox_Proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal) repo.