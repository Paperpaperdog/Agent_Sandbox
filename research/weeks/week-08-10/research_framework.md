# Research framework — Agent Sandbox Lifecycle Benchmark

**Updated 21 December 2026.** Working research framework for joint review. Bingrui confirmed the next-stage four-VM-platform scope and pause on new Fast experiments; RQ wording and final protocol still require team agreement.

## 1. Motivation

AI agents repeatedly invoke tools inside isolated, stateful execution environments. Unlike continuously serving applications, agent sessions may alternate between execution and inactivity, retain task-specific state, and create many environments concurrently.

- [ARIES](https://arxiv.org/abs/2607.29069) and [GitHub Copilot production traces](https://arxiv.org/abs/2608.00101v1) motivate intermittent execution and state retention.
- [AgentCgroup](https://arxiv.org/abs/2602.09345) shows substantial tool-level resource variation across coding tasks.
- [Sandman](https://arxiv.org/abs/2610.39711) and [DSec](https://arxiv.org/abs/2609.22978v1) motivate lifecycle management under large provisioning bursts and resource constraints.

The problem is therefore not merely how quickly a sandbox starts, but how efficiently it delivers correct execution throughout its lifetime.

## 2. Background and study scope

A logical sandbox is a persistent execution identity with a declared state contract. Its lifecycle includes acquisition, execution, idle, return and release. A logical session need not correspond to one physical Pod. Idle means no workload requests; suspension means an actual state transition. File/workspace continuity and process-memory restoration are distinct guarantees.

| Architecture/configuration | Management path |
| --- | --- |
| Native Pod | Direct Kubernetes Pod creation; baseline. |
| Agent Sandbox | Sandbox controller reconciles Kubernetes resources; cold and warm paths must be distinguished. |
| OpenSandbox Batch | Framework API and Kubernetes-managed workload Pods. |
| Agent Substrate | Actor identity and specialized scheduling/state management over WorkerPods. |
| OpenSandbox Fast (exploratory) | Multi-instance worker with Firecracker microVMs; separate bare-metal validation. |

Primary next-stage scope: four VM-based configurations on matched Grid'5000 infrastructure (Native Pod, Agent Sandbox, OpenSandbox Batch and Agent Substrate). Fast is paused for new runs; retain the adapter and historical bare-metal evidence separately. Revisit only after explicit scope agreement and a fair environment design. These are framework configurations, not five distinct isolation mechanisms. Compare entire configured systems; attribute mechanism-level effects only with supporting evidence. Security strength, LLM reasoning quality and hosted-provider rankings are outside the primary evaluation.

## 3. Related work and candidate research gap

| Existing work | Established focus | Question for our study |
| --- | --- | --- |
| [ARIES](https://arxiv.org/abs/2607.29069), [AgentCgroup](https://arxiv.org/abs/2602.09345), [Copilot traces](https://arxiv.org/abs/2608.00101v1) | Agent trajectories, idle patterns, tool-level resource dynamics. | How do these demands translate into lifecycle costs across Kubernetes-managed frameworks? |
| [Sandman](https://arxiv.org/abs/2610.39711), [DSec](https://arxiv.org/abs/2609.22978v1) | Production provisioning, lifecycle and resource-management mechanisms. | Under matched conditions, where do different implementations spend resources and encounter bottlenecks? |
| [SIGs performance tuning](https://github.com/kubernetes-sigs/agent-sandbox/blob/main/docs/performance-tuning.md) | Warm adoption, controller concurrency, pool refill and API contention. | How do native control paths compare under the same verified lifecycle workload? |
| [DeltaBox](https://arxiv.org/abs/2605.22781) | Efficient filesystem/process checkpoint and rollback. | What resource/latency trade-offs arise for verified session continuation and supported suspension policies? |
| [Agent Sandbox Benchmark](https://github.com/FrigaZzz/agent-sandbox-benchmark), [EvoCode-Bench](https://github.com/UniPat-AI/EvoCodeBench) | Provider integration and correctness tests; cumulative multi-turn coding verification. | Can common verified operations be evaluated on matched infrastructure with explicit management/runtime costs? |
| [KubeCrucible manuscript](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/7f3a747028af6f54a8550f0836845568cdae734a/ref/KubeCrucible_Paper.pdf) | Modular federation benchmark with common operations, observation rules, scenarios and resource scopes. | Adapt this methodology to stateful sandbox sessions rather than federation operations. |

**Candidate gap:** a controlled, state-aware comparison of Kubernetes-managed sandbox implementations that combines identical logical workload contracts, independently verified outcomes, explicit resource scope and cross-layer explanation of lifecycle costs under intermittent and concurrent demand.

This is the comparative question motivating the project, not a claim that sandbox benchmarks, idle management or checkpointing are new. The table is a focused synthesis of existing readings and checked primary-source summaries, not an exhaustive systematic review. Verify the gap and detailed metric definitions against full papers before asserting novelty.

## 4. Objective and research questions

**Central question:** How do different Kubernetes-based agent sandbox architectures manage session lifecycles, and what trade-offs do they introduce in performance, resource consumption and state preservation?

| Research question | Expected evidence |
| --- | --- |
| RQ1 — Lifecycle cost: which client, Kubernetes, framework, runtime and storage operations are induced by a logical session? | Per-operation verified latency and phase breakdown; API activity; component-level and total resource usage. |
| RQ2 — Load response: how do sustained or bursty session requests affect successful throughput, latency and reliability, and where do limits emerge? | Offered versus verified completed work, latency distributions, admission/queue and resource diagnostics, failures. |
| RQ3 — Idle/state: how do native idle policies and eligible explicit suspension change resource cost, return latency and state correctness? | Matched idle controls, observed transitions, resource differences, verified continuation and supported suspend/resume latency. |

This proposed RQ mapping retains lifecycle cost and load/burst response from the original E1–E3 framing, while making idle/state an explicit RQ, as in [Natalia's proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/natalia.tex). Confirm it jointly before updating the canonical proposal.

## 5. Experimental scenarios

| Scenario and unit | Controlled comparison | RQs |
| --- | --- | --- |
| A — One coding-agent session | Same recorded commands and cumulative checkpoints; vary trace and idle duration/policy. Compare matched zero-gap control, native idle and supported explicit suspend/resume separately. | RQ1, RQ3 |
| B — Verified parallel evaluation trial | Same task set and verifier; vary offered rate or batch size under fixed infrastructure and preparation. Separate sustained arrivals from bursts. | RQ1, RQ2 |
| C — Persistent user return (optional) | Multiple isolated user identities with private retained state; vary logical users, verified execution capacity and return pattern. | RQ2, RQ3 |

A captures intermittent stateful continuation; B captures concurrent lifecycle churn; C adds persistent multi-user capacity sharing only if resources and supported state contracts justify it. The benchmark replays application operations, not live LLM decisions. Trace timing and synthetic idle/load parameters must be distinguished.

## 6. Methodology and intended contribution

Following KubeCrucible's modular principle, use configuration-driven workloads, a common scenario executor, native adapters, independent state/task checks, shared monitoring and an offline analyzer. Pin versions, hardware/topology, effective resources and preparation/policy conditions. Measure both end-to-end outcomes and diagnostic phases; use a declared non-overlapping component inventory and matched baselines. Do not equate API acknowledgement, runtime readiness and verified execution.

Expected outputs: a reusable benchmark and workload manifests; a rigorous metric specification; reproducible measurements of conditional architecture/workload/policy trade-offs. The contribution is not a single performance leaderboard.

**Next step:** review the completed five-family Measurement Contract v2 draft (38 metric IDs), map each metric to implementation and evidence, then generalize the workload manifest, implement and validate the event/telemetry/analyzer contracts, and onboard additional traces. Prioritize A, then B; C remains optional. No formal repeats before a separately versioned four-platform gate and joint authorization.

**Evidence boundary:** historical five-platform 10/10 PASS establishes functional feasibility only; Fast is a separate stratum. The next-stage platform shortlist is confirmed by Bingrui; RQs, new workloads and v2 measurements remain proposed. No new experiments are authorized.

[Original research questions](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/sections/research_questions.tex) · [Existing related-work survey](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/sections/related_work_benchmarks.tex) · [Scenario protocol](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/weeks/week-03/use_case_grounded_scenario_protocol.md) · [Week 5 Scenario A contract](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/weeks/week-05/scenario_a_unified_protocol.md).
