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
adapters are implemented and now have live `reference` + `idle` validation PASS
evidence in their respective environment strata:
- **VM stratum (EnOSlib `paradoxe` VMs):** Native Pod, Agent Substrate, SIGs
  Agent Sandbox, and OpenSandbox Batch (`6103c724…`; Dec 11/13/14, including
  VM eight-cell `PASS_WITH_BATCH_RETRY` on OAR `4385937`).
- **Bare-metal stratum (`kadeploy3` KVM/Firecracker/XFS):** OpenSandbox Fast
  (`release-1.2.0`, OAR `4386202`, commit `fd001a9`, `bare_metal_stratum_gate.json`
  `gate_pass=true`) using the minimal `+netcat-openbsd` derivative (`12fbe34d…`;
  `6103c724…` failed Fast template build with `SANDBOX_STARTUP_FAILED nc_missing`).
  See [`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](./research/weeks/week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md).

Formal repeated runs (`APPROVE_REPEATS`) remain disabled pending clean-SHA
cross-stratum digest alignment and an authorized `aggregate_campaign_gate_v1`.
Historical [OpenSandbox / Fast Sandbox PoC](./research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md)
remains functional evidence only, not a Scenario A measurement.

## Research

See [research/README.md](./research/README.md) for the Agent Sandbox Lifecycle Churn plan and the Week 4 historical materials.
Deployment code next to the proposal is a **dated snapshot** relative to the
canonical [Agent_Sandbox_Proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal) repo.