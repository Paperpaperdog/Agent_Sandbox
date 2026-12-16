# Post-meeting feedback and three-week action plan

**Date:** 16 December 2026  
**Scope:** Agent Sandbox research project, following the Weeks 6–7 progress review with Chih-Kai  
**Status:** Discussion draft — proposed work, not an approved revised experimental protocol

The immediate goal is to make the research argument and measurement methodology clear **before the next meeting**. The benchmark's metric contract should become the stable foundation for adding workloads and platforms. We should not expand the formal experiment matrix until that foundation is reviewed.

## 1. Supervisor feedback — concise summary

The following summarizes the feedback reported after the meeting; it is a paraphrase, not a verbatim transcript.

| # | Feedback | Required response |
| --- | --- | --- |
| 1 | Clarify what the driver is, how it is implemented, what methods/tools it uses, and whether its operations are comparable across platforms. | Document the driver architecture, actual adapter paths, common observable contract, and limits of alignment. |
| 2 | Explain why OpenSandbox Fast was deployed on bare metal and whether it can be fairly compared with the VM-based frameworks. Consider excluding Fast. | Assess host requirements, feasible common environments, research coverage, and engineering cost. Agree on a primary platform shortlist. |
| 3 | If the comparison is reduced to four platforms, consider adding more traces; the current single Django trace is too limited. | Select a small, diverse, reproducible workload suite and make workload configuration independent of the driver. |
| 4 | Some measured values look unusual, while other results do not reveal or explain meaningful differences. Go deeper rather than only reporting aggregate timings. | Audit existing measurements, isolate anomalous phases, and design mechanism-level diagnostics tied to research questions. |
| 5 | The native-idle experiments did not exhibit suspension. Try longer idle periods or an explicit suspension policy. | Distinguish inactivity from suspension; audit actual capabilities and timeouts, then test longer native idle and comparable explicit suspend/resume separately. |
| 6 | Metric definitions are not sufficiently precise. Every metric needs a clear definition and formula. | Produce a versioned metric dictionary with observable events, formula, unit, data source, scope, validity and aggregation rules. |
| 7 | Memory GiB·s values look unusual, CPU-seconds is not a familiar Kubernetes-facing presentation metric, and the measured accounting boundary is unclear. | Explain and validate the raw counters; use widely understood Kubernetes resource metrics where suitable; establish a consistent resource scope and report limitations. |

**Overarching request for the next meeting:** explain the entire project coherently: motivation, background, existing research, remaining research gap, our research objectives and questions, and how the benchmark will answer them. Define metrics rigorously enough that onboarding another validated trace does not require redesigning the measurement pipeline.

## 2. Three-week to-do list

The weeks below are relative planning periods (Weeks 8–10), not fixed reservation dates or guaranteed completion dates. Reprioritize with Natalia and Chih-Kai at the next meeting. The research narrative and metric specification take precedence over running more experiments.

| Period | Priority | To-do | Expected deliverable / review gate |
| --- | --- | --- | --- |
| **Week 8 — before next meeting** | P0 | Reconcile the proposal's research questions and scenarios; refresh the related-work/evidence matrix; define the intended contribution and claim boundaries. | Concise research storyline, RQ-to-scenario-to-metric matrix, and open decisions. |
| Week 8 | P0 | Inventory every current and proposed metric; resolve ambiguous endpoints and units; specify formulas, collection sources, component scope, validity and aggregation. | Draft **Measurement Contract v2** and machine-readable metric dictionary design for review. |
| Week 8 | P0 | Explain the existing Python driver and adapters; compare platform capabilities, isolation runtimes and deployment environments; evaluate Fast's place in the study. | Driver/interface diagram, operation mapping, capability/environment matrix; recommended platform scope with alternatives. |
| Week 8 | P0 | Preserve the frozen validation evidence; identify the CP Git metadata preflight failure and diagnose it offline. | Failure evidence and reproducible sync/check procedure; no new live run authorized. |
| **Week 9 — make methodology executable** | P1 | Incorporate meeting decisions. Refactor trace-specific assumptions into a workload specification; define adapter contracts, event schema and reference controls. | Generic driver design and offline tests; versioned schema/configuration. |
| Week 9 | P1 | Implement or prototype agreed primary measurements and monitoring; audit historical anomalies against independent observations. | Metric extraction tests, monitoring queries, instrumentation sanity-check plan, anomaly diagnostic results or clearly labeled blockers. |
| Week 9 | P1 | Shortlist additional public traces, reconstruct environments and prepare trace-specific verifiers. Audit supported idle/suspend semantics. | Initial workload suite candidates, provenance and acceptance manifests; native-policy and mechanism experiment design. |
| **Week 10 — validate the revised benchmark** | P1 | Complete offline regression checks; when authorized and resources are available, perform small, targeted live feasibility runs with the revised contract. | Repeatable deployment preflight, measurement validation, correctness checks and clearly separated pilot datasets. |
| Week 10 | P2 | Review workload coverage, resource scope, idle policy, measurement validity, run budget and variability; agree formal matrix and freeze criteria. | Revised experimental protocol and campaign readiness decision. Formal runs only after explicit authorization. |

**Before the next meeting, the minimum review package is:** (1) a short research narrative, (2) a related-work gap matrix, (3) the complete draft metric catalog, (4) driver and platform scope explanation, and (5) decisions requiring supervisor agreement. Implementation is secondary to agreement on the methodology.

## 3. Detailed action outline — to refine together

### 3.1 Research framing and evidence (P0)

**Purpose:** restore a direct connection between the scientific problem and the experiments. Avoid treating the current implementation or the available platforms as the research objective.

- **Motivation:** explain why agent sessions are stateful, intermittent and potentially bursty; why creation alone is insufficient to characterize their infrastructure costs; and who benefits from understanding lifecycle and resource trade-offs.
- **Background:** define logical sandbox/session, execution environment, Kubernetes Pod, actor/worker pool, control plane, isolation runtime, state fidelity, idle policy, suspend/resume and lifecycle churn. Separate orchestration architecture from isolation technology and resource allocation.
- **Related work:** organize the existing literature and engineering studies by problem rather than by platform name: provisioning and warm pools, sustained/burst demand, agent workload characterization, resource efficiency, checkpoint/restore, and reusable benchmarks. For each source record its actual tested systems, workload, hardware, state contract, metric definitions, findings, and limitations. Recheck the primary sources and pins before making a novelty claim.
- **Research gap:** identify the comparative questions not answered by the reviewed studies under matched workload and correctness requirements. Candidate gap: architecture-aware lifecycle measurement with consistent logical session semantics and qualified attribution of client, Kubernetes, specialized management and runtime costs. Do not claim that sandbox benchmarks, cold starts, snapshots, or resource monitoring are themselves novel.
- **Research objective:** characterize when and why Kubernetes-managed sandbox implementations differ under comparable agent-derived lifecycle workloads. The benchmark is a method and reproducible artifact; it is not a product leaderboard or an LLM-quality evaluation.
- **Research questions and scenario mapping:** reconcile the older E1/E2/E3 lifecycle-churn proposal with the later A/B/C use-case-grounded plan. The main proposal currently emphasizes per-lifecycle cost, sustained churn and bursts, while `natalia.tex` also explicitly frames idle/state trade-offs. Agree on one canonical RQ list and use it in the proposal, experiment contracts, metric dictionary and slides.
- **Candidate RQ mapping for discussion, not a decision:** RQ1 cost placement (which operations/resources are induced and where); RQ2 load response (throughput, latency, failures and bottlenecks under sustained/bursty demand); RQ3 idle/state (resource savings, continuation/wake latency and correctness). A investigates coding-agent continuation, B investigates parallel evaluation and churn, C is an optional persistent multi-user extension. Confirm the scope of B/C rather than silently deleting them or claiming they are implemented.
- **Claims:** separate confirmed observations, hypotheses and future experiments. Keep the existing 10/10 validation result as evidence of feasibility, not evidence of population performance or a complete answer to all RQs.

**Deliverable:** a concise research narrative and a table with columns `RQ | hypothesis / question | scenario | independent variables | control | primary metrics | explanatory diagnostics | supported claim`. Every primary metric must have a reason to exist. Every proposed claim needs corresponding evidence.

**Review sources:** [joint proposal research questions](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/sections/research_questions.tex), [related work](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/sections/related_work_benchmarks.tex), [methodology](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/sections/methodology.tex), [Natalia's integrated proposal](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/natalia.tex), [Week 5 unified Scenario A protocol](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/0fe50603b9df9d288192ac38b83dc6433a44c60b/weeks/week-05/scenario_a_unified_protocol.md).

### 3.2 Platform scope and comparability (P0)

**Current evidence:** Native Pod, Agent Substrate, Agent Sandbox and OpenSandbox Batch passed the worker-pinned VM eight-cell validation; OpenSandbox Fast passed a separate bare-metal two-cell validation. These are different experimental strata, not one matched performance population.

- Document how each logical sandbox maps to Kubernetes resources, controller(s), worker/runtime, storage and transport.
- Investigate the exact tested Fast version's KVM, nested virtualization, filesystem, network and host prerequisites. Distinguish why our tested deployment used bare metal from a universal bare-metal requirement; inspect actual feasibility before asserting a restriction.
- Compare three options: (i) four VM-based configurations as the primary comparison, preserving Fast as exploratory evidence; (ii) a matched bare-metal testbed for all platforms; (iii) a common VM testbed with verified nested virtualization and the required storage/network features.
- Assess which architectural coverage is lost by removing Fast from the main comparison, especially if the intended claim concerns microVMs or multi-instance worker architectures. Four configurations need not represent four distinct architecture or isolation families.
- Pin or record node placement, VM topology, Kubernetes version, runtime/isolation class, image, CPU/memory requests and limits, effective QoS, cache/template readiness, warm-pool budget, client placement, storage and native policy.
- Separate whole-framework end-to-end comparisons from mechanism-level comparisons. Do not normalize away a native implementation difference without changing the research question.

**Proposed default for discussion:** focus the next controlled pilot on the four already aligned VM-based platforms. Retain all Fast code and evidence. Do not remove Fast from the project or modify the frozen five-platform acceptance gate before agreement.

**Deliverable:** platform decision matrix with required capabilities, evidence, comparability constraints, research impact and estimated implementation effort; explicit approval of the primary scope.

### 3.3 Driver, adapters and workload independence (P0 design / P1 implementation)

**Existing implementation:** the custom Python [ScenarioADriver](../../../benchmark/scenarios/scenario_a.py) uses a [PlatformAdapter protocol](../../../benchmark/adapters/base.py), a common replay service, checkpoint verifiers and an event recorder. It is not EnOSlib, a sandbox runtime, or a third-party benchmark product. EnOSlib provisions infrastructure; the driver executes the benchmark.

- Explain the driver flow: acquire, prepare/verify trace, replay a declared segment, verify expected state, observe idle, re-verify/continue, release and collect evidence.
- Document actual adapter mappings for each operation. In particular, distinguish Native Pod port-forward/HTTP, Substrate actor APIs/proxy, Agent Sandbox exec-mediated requests and OpenSandbox SDK paths. Document optional capabilities and unsupported operations rather than assuming identical APIs.
- Specify common observable endpoints and service-level assertions. Platform readiness flags alone are not necessarily equivalent to usable execution.
- Preserve the native end-to-end path for the framework comparison; use common in-sandbox replay instrumentation to separate execution from external overhead. Record measurement overhead and transport/reconnection behavior.
- Remove hard-coded Django-specific cycle ranges and verifier dependency from the generic experiment flow. Define a versioned workload manifest with pinned image/trace, segment list, task verifier, state contract, initial state, resource profile and declared preparation requirements.
- Keep metric extraction independent of workload-specific assertions and step counts. The same canonical event schema should support any eligible workload; do not make metrics depend on file names or Django-specific values.
- Define a configuration-driven runner, preflight, validation gate and analysis entry point. Missing optional capabilities or telemetry must have explicit status codes. Retain event logs and failure evidence.

**Definition of done for the intended one-command workflow:** after a new trace has been reconstructed, independently verified and described in a manifest, the unchanged common driver, eligible adapters, metric extraction and reporting pipeline can run it without trace-specific modifications to the measurement logic. Trace onboarding is still real work; a new raw trace is not automatically replayable.

**Deliverable:** architecture diagram, adapter operation/contract table, workload manifest draft, event-schema draft, and unit/integration test outline. Start with a synthetic fixture and the historical Django trace before adopting new tasks.

### 3.4 Measurement Contract v2 — the benchmark foundation (P0)

Do not finalize metrics by copying names from prior slides. First define the research purpose and observable semantics; then select counters and implement extraction. The full catalog is a separate deliverable for joint refinement.

#### A. Inventory and reconcile existing definitions

- Read the current [measurement contract](../week-06-07/scenario_a_measurement_contract.md), [driver](../../../benchmark/scenarios/scenario_a.py), [resource integration](../../../benchmark/metrics/resources.py), [cgroup sampler](../../../benchmark/metrics/cgroup_sample.py), adapters and actual event records.
- Build a crosswalk of proposal metric, current code/event field, actual timing or resource scope, intended v2 definition, and migration/revalidation requirement.
- Resolve differences such as acquisition-to-ready versus request-to-first-verified-command, and first-cycle completion versus execution-only latency. The existing first-cycle metric includes post-acquire preparation/trace verification and client observation overhead; do not relabel it as pure workload execution.
- Audit whether timing depends on polling cadence, transport setup, warm-up, sampling/observer overhead, and benchmark preparation. Use monotonic durations within each clock domain; never subtract absolute monotonic timestamps from separate hosts.
- Version the new contract, event schema and metric IDs. Preserve historical metric semantics and original evidence; do not silently reinterpret them as v2 values.

#### B. Required fields for every metric

| Field | What must be specified |
| --- | --- |
| Identity | Stable metric ID, version, name and short description. |
| Scientific purpose | RQ, scenario and interpretation; primary outcome or diagnostic. |
| Unit of observation | Session, replay segment, continuation, request, component, node or observation window. |
| Operational definition | Observable start/end conditions, included and excluded work, scope/state requirements. |
| Formula and unit | Mathematical definition, normalization denominator, conversions, valid domain and reference/control. |
| Collection | Exact event/counter name, endpoint, metric type, labels, timestamp clock, sampling/scrape interval and collector placement. |
| Scope | Measured system components, ownership, shared infrastructure, cache/preparation condition and non-overlapping aggregation. |
| Validity | Required evidence, missing samples, counter resets, unsupported capabilities, failures, deadlines, censoring and coverage thresholds. |
| Statistics | Independent repetition unit, within-session correlation, aggregation, distribution summaries, sample counts and uncertainty. |
| Reproducibility | Configuration/version pins, raw evidence, extraction code and a test fixture with a known expected result. |

#### C. Candidate metric families (review and prune)

The following is a starting catalog, not a frozen set of primary metrics. Each candidate must pass the definition and collection checks above.

| Group | Candidate primary quantities | Supporting diagnostics / questions |
| --- | --- | --- |
| Lifecycle and execution | Time to first independently verified command; verified execution/continuation latency; logical deletion and physical reclaim latency. | API acceptance, scheduling/startup/readiness, trace preparation, server-side execution, transport, verifier, polling, phased cleanup. |
| Idle and state lifecycle | Verified continuation; state preservation; explicit suspend/resume latency and idle savings where comparable. | Observed policy transitions, timeout-to-suspend, snapshot I/O and size, filesystem vs process-memory fidelity. |
| Resource usage | Average CPU usage (cores or mCPU); average and sampled peak memory working set (MiB); platform baseline and incremental usage; requested/reserved capacity separately. | CPU time, memory integral, RSS/cache, throttling, disk/storage/network activity, per-component attribution. |
| Control-plane overhead | Kubernetes API writes and management-component resource usage per verified logical unit, with raw totals. | API latency, scheduler/controller activity, queues, etcd/storage and specialized management paths if available. |
| Throughput and load response | Verified logical units/s, offered rate, success fraction and burst drain time (especially B). | Achieved concurrency, admission/pool limits, pending work, failures and saturation indicators. |
| Correctness and reliability | Verified completion fraction, required state-check pass rate, failure/timeout/incomplete counts, cleanup correctness. | Error classification, capability-specific tests, retained-state and isolation probes. |

For the next meeting, prepare **one definition sheet per metric** or a structured dictionary. The eventual primary set should stay small, with explanatory metrics collected when they serve a hypothesis.

#### D. Example definition structure (illustrative, pending review)

For a candidate verified-continuation latency, define the return-request event after a declared idle interval, require successful verification of the previous checkpoint, and compute the elapsed driver-monotonic duration in milliseconds. Explicitly decide whether the endpoint is checkpoint re-verification or the first verified *new command*; these are distinct metrics. Record transport and verifier durations separately. A failure is an outcome with no fabricated successful latency.

For average CPU usage, a compatible cumulative counter difference divided by the valid measured duration gives average CPU cores; multiply by 1,000 for mCPU. For memory, identify a consistent working-set gauge and calculate a time-weighted average in MiB plus observed sampled peak. The full formulas, component set, valid sample rules and expected-value tests belong in the metric contract. Do not convert an old `memory.current` integral into a claimed working-set measurement.

#### E. Validation before formal measurement

- Test known durations and resource loads; compare derived outputs with expected values and an independent telemetry source.
- Test missing samples, counter resets, disappearing/recreated resources, partial runs, zero successful completions and unsupported mechanisms.
- Verify that instrumentation does not accidentally keep a sandbox active, that start/end events are recorded on the right clock, and that observation overhead is disclosed or controlled.
- Agree the statistical plan before examining formal results. Retain all attempts; report raw small-cell samples, median/range, success/failure/timeout counts and uncertainty. Use tail percentiles only with an adequate sample count. Three idle gaps in one session are not three independent repetitions.
- Store raw events, raw telemetry, queries and versioned derived outputs. A metric is unavailable until its collection and extraction have been validated; absence is not zero.

**Deliverable / gate:** jointly reviewed metric dictionary and Measurement Contract v2, followed by automated tests and a live measurement sanity check. Additional traces should reuse this contract rather than invent new metric definitions.

### 3.5 Resource measurement and anomaly investigation (P1)

**Problem:** the historical measurements use heterogeneous scopes. Native Pod / Agent Sandbox / Batch are Pod-oriented, Substrate uses a shared Worker Pod, and Fast uses a host Firecracker process. Same units do not establish equal scope. A low observed value need not be a bug, but requires verification before interpretation.

- Reconstruct selected historical results from raw timestamps and counters. Explain CPU-seconds as CPU time and GiB-seconds as memory occupancy integrated over time; neither is an allocated resource amount.
- Check low NP/AS memory observations, cgroup identity and parent/child membership, runtime processes, cache accounting, request/limit values and observer effects. Cross-check with independently obtained metrics on a known small load.
- Evaluate the Kubernetes resource metrics pipeline, kubelet/cAdvisor, Prometheus and node-level metrics. Prefer commonly interpretable primary reporting units (mCPU and MiB working set) if supported consistently; retain integrals/cumulative counters as raw or auxiliary quantities when meaningful.
- Verify actual endpoints and availability on the pinned cluster, metric types and units, sample rate/resolution, scrape overhead, and label selection. Avoid summing parent and child cgroups or otherwise double-counting. `kubectl top` is a possible sanity check, not a substitute for precise time-series instrumentation.
- Replace the ambiguous table heading with an explicit **resource measurement scope** and a component inventory. Design a consistent platform-level comparison: no-session baseline, matched one-session observation and incremental cost, including applicable platform management and worker components. Define common cluster infrastructure separately; do not infer per-actor values from an entire shared Worker Pod.
- Retain component-level diagnostics for mechanisms. Publish baseline, measured totals and derived differences with variability and limitations, rather than forcing every platform into an artificial per-sandbox counter.
- Investigate long cleanup (~31–32 s for Native Pod and Agent Sandbox), Substrate transport cost, and other discrepancies with phase timestamps and raw events. If Fast is retained, audit its cache/template/readiness and acquisition order separately. Treat termination grace period and cache effects as hypotheses until confirmed.

**Deliverable:** resource-scope diagram and component inventory, measurement/monitoring plan, cross-validation results, and anomaly log structured as `observation | hypotheses | test | evidence | conclusion / unresolved`.

### 3.6 Workload suite and validation (P1)

- Keep django-11099 as a regression and historical baseline.
- Select candidate recorded public traces using criteria declared in advance: source and license/provenance, replay feasibility, deterministic command effects or documented nondeterminism, task length, compute/I/O/state characteristics, environment preparation, and feasible independent verification.
- Prefer a small initial suite (e.g. current trace plus two additional traces, subject to feasibility). Do not choose traces only because they produce large platform differences. Distinguish execution-time peaks from state that persists into idle.
- Reconstruct and pin each image/trace; document changes from upstream and required dependencies. Identify checkpoints with meaningful cumulative assertions and validate state across interruption before adding a task to the suite.
- Run a reference/smoke acceptance sequence for each newly supported workload and eligible platform. Use identical trace and assertion semantics across compared platforms.
- Record trace-specific profiles separately; do not combine all trace latencies into one unqualified average or ranking.

**Deliverable:** workload selection table, pinned manifests, independent verifiers, acceptance evidence and a generic configuration-based launch example.

### 3.7 Native policy and explicit state-management experiments (P1)

- Audit platform versions, configured idle TTLs, explicit suspend/pause/resume interfaces and state fidelity (files/database versus process and memory). Verify whether resource reclamation actually occurs. Distinguish expiration/destruction or new-session recreation from restoration of the same logical session.
- Preserve the original native-idle result: no automatic suspension was observed under the tested 243 s gaps and configurations. Current Substrate documentation/implementation review in the repository indicates a client-explicit SuspendActor path. Longer waiting is not guaranteed to trigger an unsupported automatic policy.
- Design a **matched zero-gap control** with the same relevant re-verifications and transport procedure; distinguish it from the historical four-check reference.
- Propose a small native-idle sensitivity pilot using the existing duration and a longer duration selected after policy/timeout audit and feasibility review. Clearly label synthetic durations and any tuned policy as separate configurations.
- Propose a separate explicit suspend/resume mechanism pilot on eligible platforms, with verified suspended state, a defined waiting interval, a resume event and the agreed state-correctness contract. Compare resource savings and additional wake/continuation latency under matched conditions. Unsupported mechanisms remain N/A, not zero or failures.
- Decide how these experiments answer RQ3 and whether they generalize to optional persistent multi-user experiments. Avoid a full factorial duration × trace × platform sweep before pilot evidence.

**Deliverable:** capability matrix, matched-control/native-policy/explicit-mechanism protocol drafts, and acceptance criteria for observed transitions and correctness.

### 3.8 Infrastructure, readiness and execution plan (P0/P2)

- Preserve the historical five-platform validation artifacts and their exact Git/config/image/trace provenance. The revised protocol must have its own version and validation gate; do not weaken the existing gate to accept a different scope.
- Based on the 16 December status reported by the team, OAR 4387115 ended; deployment succeeded but CP execution Git metadata verification failed, and formal repeats were not launched. Verify the failure log, reproduce the transfer/check failure offline and fix it without bypassing the clean-tree/provenance check.
- Add a fail-fast path and useful failure evidence, with safe resource release when preflight cannot proceed. Verify synchronization and remote Git identity before relying on another reservation.
- After scope/metrics/workload decisions, estimate the actual run budget, including idle, deployment, verification, cleanup, baselines, independent repetitions and failed attempts. Select a minimal pilot rather than promising a full three-week campaign regardless of capacity.
- Only use a new authorized reservation. Require verified environment, measurement readiness, pilot acceptance, durable preservation and explicit approval before starting formal repetitions. Keep `APPROVE_REPEATS=0` until that decision.

**Deliverable:** offline repair evidence, updated preflight checklist and versioned formal-run readiness checklist. Live validation is conditional on authorization and resource availability.

## 4. Decisions to discuss together at the next meeting

| Decision | Question to resolve |
| --- | --- |
| D1 — Research scope | Which canonical RQs and contributions? How do A/B and optional C map to them? |
| D2 — Platform scope | Four VM-based configurations as the main study, or align Fast on a common environment? Which architecture claims remain supported? |
| D3 — Evaluation level | Which outcomes measure user-visible framework performance, and which measure underlying mechanisms? |
| D4 — Metric contract | Which metrics are primary, what are their exact observable endpoints/formulas, and which are explanatory only? |
| D5 — Resource scope | Which components belong to platform-wide, incremental, and diagnostic measurements? Which standard monitoring sources are feasible? |
| D6 — Workloads | Which trace characteristics, selection criteria, and verifier requirements define the first suite? |
| D7 — Idle/state | Which duration sensitivity and native/explicit policies are meaningful and comparable? What state fidelity is required? |
| D8 — Implementation / budget | Who owns each deliverable, when is the next review, and what is feasible within the available Grid'5000 and project time? |

Suggested working method: agree on the research and metric contract jointly; then split workload/driver and platform/telemetry workstreams if useful, with shared tests and a common review gate. No individual assignments or reservation commitments are assumed here.

## 5. Existing evidence and boundaries

- [Weeks 6–7 presentation outline](../week-06-07/reporting/scenario_a_progress_presentation_outline.md)
- [Measurement contract (historical)](../week-06-07/scenario_a_measurement_contract.md)
- [Frozen VM eight-cell analysis](../week-06-07/scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md)
- [Fast bare-metal validation analysis](../week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md)
- [Substrate native idle root-cause analysis](../week-06-07/scenario_a_substrate_idle_root_cause_2026-12-11.md)
- [Existing explicit suspend/resume plan](../week-06-07/scenario_a_explicit_suspend_resume_plan_2026-12-11.md)
- [Resource sampler and integration code](../../../benchmark/metrics/)
- [Aggregate offline gate](../week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json)

**Status boundary:** This file is a planning document. It does not change the existing experiment configuration, metric implementation, platform scope, validation status or authorization. The suggested monitoring methods, extra traces, revised metric contract and proposed experiments remain to be reviewed and validated. In particular, the latest OAR failure is a team-reported status, not a root cause established by this document.

**Success criterion for the next stage:** a coherent research argument and a tested, workload-independent measurement contract that make adding a *validated* trace a configuration-driven operation, rather than a new benchmarking methodology each time.
