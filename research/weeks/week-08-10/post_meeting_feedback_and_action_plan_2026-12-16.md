# Post-meeting feedback and action plan

**Updated 21 December 2026 — Working plan for Weeks 8–10.** Fast is paused by Bingrui's decision; remaining research/protocol decisions require joint review.

## Supervisor feedback

- Clarify the driver: implementation, tools, adapter mappings and cross-platform comparability.
- Explain Fast's bare-metal deployment; consider excluding it if a fair comparison is impractical.
- Broaden the workload suite beyond the single Django trace.
- Investigate unusual results and measure the mechanisms behind performance differences.
- Investigate longer idle intervals and explicit suspension separately.
- Define every metric precisely, including its formula, endpoints, units and measurement method.
- Review CPU/memory reporting, justify every metric's origin, define a consistent resource measurement scope, and address why standard observability tools (`kube-prometheus-stack` / Prometheus / Grafana) are used or not used.

**Before the next meeting:** establish the research narrative (motivation, background, related work, gap, objectives and methodology) and a rigorous, workload-independent metric contract.

## Three-week to-do list

| Week | Tasks | Deliverable |
| --- | --- | --- |
| 8 | Agree on research scope, questions, platform shortlist, driver contracts and metric definitions. | Research outline and Measurement Contract v2 draft. |
| 9 | Refactor workload configuration; validate telemetry; investigate anomalies; prepare additional traces and idle-policy tests. | Generic driver, measurement tests and workload candidates. |
| 10 | Run targeted pilots if authorized; review correctness, comparability and variability; freeze the revised protocol. | Pilot report and formal experiment readiness decision. |

## Action outline

**1. Research framing (P0).** Review existing studies by their workloads, systems, metrics and limitations. Establish the comparative gap and align the proposal's research questions: cost placement (RQ1), load response (RQ2), and idle/state trade-offs (RQ3). Map A (coding continuation), B (parallel evaluation) and optional C (persistent users) to questions, controls and evidence. These mappings remain subject to joint agreement.

**2. Platform scope (P0).** Use the four validated VM-based configurations for next-stage work: Native Pod, Substrate, Agent Sandbox and OpenSandbox Batch. Pause new Fast experiments; preserve its adapter and separate bare-metal evidence. Revisit only after explicit agreement and a fair environment design.

**3. Driver and workloads (P0 design, P1 implementation).** Document the existing Python driver, native adapter calls and common completion conditions. Move fixed Django segments and verifier selection into a manifest containing image/trace pins, segments and assertions. Start with the existing trace plus two additional validated traces. Once onboarded, each trace should reuse the same runner, metrics and analyzer without modifying measurement logic.

**4. Measurement Contract v2 (P0).** The five-family v2 draft is complete (38 metric IDs). Review definitions, build a metric-to-code implementation matrix, and validate instrumentation; separate primary outcomes from diagnostics.

| Family | Candidate measures |
| --- | --- |
| Lifecycle | First verified command, execution, continuation, suspend/resume and logical/physical cleanup latency. |
| Resources | Average CPU (mCPU), average/peak memory working set (MiB), baseline and incremental cost. |
| Management | Kubernetes API operations and platform/control-plane resource costs. |
| Load response | Offered rate, verified throughput and completion latency. |
| Correctness | State preservation, success, failure, timeout and reclamation outcomes. |

For every metric, specify its RQ, formula, unit, start/end events, window, component scope, exact source, sampling, validity and aggregation. Validate with known inputs and independent measurements. Distinguish workload execution from transport, polling and verification. Retain all attempts; idle gaps within one session are not independent repetitions.

**5. Resource, observability stack and idle diagnostics (P1).** Check the low historical NP/AS memory values, 31–32 s cleanup and Substrate transport cost. Evaluate standard `kube-prometheus-stack` (Prometheus/cAdvisor) with a consistent component inventory and no-session baseline; do not relabel old memory integrals as working set. Include an explicit **Grafana checkpoint**: either use Grafana optionally during pilots as a Scope `B` visual diagnostic/sanity-check against our offline analyzer, or explicitly document why Prometheus/cAdvisor + offline raw-counter analysis (same pattern as KubeCrucible) is used instead of Grafana dashboards for canonical benchmark metrics (Grafana is a visualization UI over PromQL, cannot verify agent task/state endpoints or sub-second client lifecycle boundaries, and PromQL `rate()`/`increase()` extrapolate across windows). Compare matched zero-gap control, native idle and supported explicit suspend/resume separately. Select longer idle durations after auditing actual platform policies and state fidelity.

**6. Readiness (P0/P2).** Fix and reproduce the CP Git metadata preflight failure offline. Preserve the 10/10 historical functional validation results and define a separate revised validation gate. Do not start formal repetitions until scope, metric contract, pilots, budget and authorization are agreed.

## Decisions for the next meeting

Confirm the canonical research questions, four-platform scope with the team, common operation endpoints, resource scope, core metrics, workload selection and idle/suspend semantics. Assign ownership after agreement.

**Status:** Fast pause confirmed by Bingrui; other proposals await joint review. No experiment launched. The earlier detailed outline remains available in [Git history](https://github.com/Paperpaperdog/Agent_Sandbox/blob/fc889127a80a02874d574b9bf6aeb3e6d8b541d4/research/weeks/week-08-10/post_meeting_feedback_and_action_plan_2026-12-16.md).
