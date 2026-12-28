# Engineering roadmap — Weeks 9–10 (21 December 2026)

## Decision and evidence boundary

Bingrui confirmed: pause new OpenSandbox Fast experiments. Primary comparison uses Native Pod, Agent Substrate, SIGs Agent Sandbox and OpenSandbox Batch on matched VM infrastructure. Preserve Fast adapter, frozen config and separate bare-metal artifacts. No claim that these four configurations represent four distinct isolation mechanisms. Research framing and final protocol still require joint review.

Historical v1: VM 8/8 PASS (44228aa, OAR 4386406), Fast 2/2 PASS (55a10e0, OAR 4386453); equivalence-aware aggregate PASS, 191/191 reported offline tests. These establish feasibility, not v2 validation or performance ranking. No new cluster runs or repeat authorization.

Canonical research notes: [framework](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/main/weeks/week-08-10/research_framework.md), [measurement contract](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/main/weeks/week-08-10/measurement_contract_v2.md).

## Architecture and implementation sequence

| Priority | Task | Acceptance |
| --- | --- | --- |
| P0 | Audit driver, adapters, recorder, resource sampler and analyzer against all 38 v2 metric IDs | Mapping with source, event, formula, scope, validity and test; no unsupported metric labeled implemented |
| P0 | Resolve CP Git metadata preflight failure offline | Reproducible failing fixture and passing regression; no bypass of authorization |
| P0 | Define workload manifest and adapter completion contract | Image/trace digest, variable segments, verifier selection and independent checks; no platform-specific workload semantics |
| P1 | Implement versioned event schema and offline analyzer | Monotonic endpoints, explicit unit IDs, terminal outcomes, missing/invalid evidence and cleanup checks; v1 artifacts remain readable |
| P1 | Validate K/F/S resource inventory and telemetry | Non-overlapping components, matched no-session baseline, CPU counter and working-set fixtures, missing/reset handling, calibrated effective cadence, and explicit `kube-prometheus-stack` / Grafana checkpoint (optional Scope `B` pilot diagnostic vs. justified offline raw-counter analyzer) |
| P1 | Investigate anomalous historical measurements | NP/SIGs memory, 31–32 s cleanup, Substrate transport; phase evidence rather than inferred causes |
| P1 | Onboard two additional real traces | Reproducible pins, deterministic replay, independent cumulative verification, no driver/metric code edits for each trace |
| P2 | Define revised four-platform validation gate | A reference + native idle on each platform (8 cells per workload/config where applicable); explicit suspension separate, supported mechanisms only |
| P2 | Targeted pilots after authorization | Validate state, telemetry, comparability and variation; select longer idle from actual policy audit; no formal repeats until sign-off |

## Scope of implementation

Scenario A first (RQ1 lifecycle cost and RQ3 idle/state). Scenario B follows (RQ1/RQ2 load) with independent offered-rate and burst experiments; C optional. Keep workload, scenario, native adapter, verification, telemetry and analysis distinct. Start with lifecycle/correctness and resource measurement; implement CP and load metrics with their relevant scenarios rather than reporting placeholders as zero. Preserve historical v1 configuration and evidence. Do not silently relax the historical five-platform gate; design a separately versioned four-platform v2 gate. Existing launch paths are not changed by this note.

## Week 9–10 deliverables

Week 9: metric-to-code mapping, reviewed manifest/event contracts, offline regression tests and telemetry calibration plan. Week 10: workload candidates, revised gate, authorized targeted pilots if ready, and review of the final protocol. If cluster access or approval is missing, record BLOCKED and continue offline. No Fast execution, no 50-run campaign, no changes to historical evidence.

Ownership and RQ wording to be agreed with Natalia and Chih-Kai; no new work assigned on their behalf.
