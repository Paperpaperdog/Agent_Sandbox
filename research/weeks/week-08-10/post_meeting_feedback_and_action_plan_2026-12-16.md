# Post-meeting feedback and action plan

**16 December 2026 — Discussion draft for Weeks 8–10.**

## Supervisor feedback

- Clarify the driver: implementation, tools, adapter mappings and cross-platform comparability.
- Explain Fast's bare-metal deployment; consider excluding it if a fair comparison is impractical.
- Broaden the workload suite beyond the single Django trace.
- Investigate unusual results and measure the mechanisms behind performance differences.
- Investigate longer idle intervals and explicit suspension separately.
- Define every metric precisely, including its formula, endpoints, units and measurement method.
- Review CPU/memory reporting and define a consistent resource measurement scope.

**Before the next meeting:** establish the research narrative (motivation, background, related work, gap, objectives and methodology) and a rigorous, workload-independent metric contract.

## Three-week to-do list

| Week | Tasks | Deliverable |
| --- | --- | --- |
| 8 | Agree on research scope, questions, platform shortlist, driver contracts and metric definitions. | Research outline and Measurement Contract v2 draft. |
| 9 | Refactor workload configuration; validate telemetry; investigate anomalies; prepare additional traces and idle-policy tests. | Generic driver, measurement tests and workload candidates. |
| 10 | Run targeted pilots if authorized; review correctness, comparability and variability; freeze the revised protocol. | Pilot report and formal experiment readiness decision. |

## Action outline

**1. Research framing (P0).** Review existing studies by their workloads, systems, metrics and limitations. Establish the comparative gap and align the proposal's research questions: cost placement (RQ1), load response (RQ2), and idle/state trade-offs (RQ3). Map A (coding continuation), B (parallel evaluation) and optional C (persistent users) to questions, controls and evidence. These mappings remain subject to joint agreement.

**2. Platform scope (P0).** Prefer the four validated VM-based configurations for the next controlled pilot: Native Pod, Substrate, Agent Sandbox and OpenSandbox Batch. Assess Fast's KVM/storage requirements, common-environment alternatives and lost architecture coverage before deciding whether to exclude it from the main comparison. Preserve its validation evidence.

**3. Driver and workloads (P0 design, P1 implementation).** Document the existing Python driver, native adapter calls and common completion conditions. Move fixed Django segments and verifier selection into a manifest containing image/trace pins, segments and assertions. Start with the existing trace plus two additional validated traces. Once onboarded, each trace should reuse the same runner, metrics and analyzer without modifying measurement logic.

**4. Measurement Contract v2 (P0).** Inventory the current metrics and revise the following families; separate primary outcomes from diagnostics.

| Family | Candidate measures |
| --- | --- |
| Lifecycle | First verified command, execution, continuation, suspend/resume and logical/physical cleanup latency. |
| Resources | Average CPU (mCPU), average/peak memory working set (MiB), baseline and incremental cost. |
| Management | Kubernetes API operations and platform/control-plane resource costs. |
| Load response | Offered rate, verified throughput and completion latency. |
| Correctness | State preservation, success, failure, timeout and reclamation outcomes. |

For every metric, specify its RQ, formula, unit, start/end events, window, component scope, exact source, sampling, validity and aggregation. Validate with known inputs and independent measurements. Distinguish workload execution from transport, polling and verification. Retain all attempts; idle gaps within one session are not independent repetitions.

**5. Resource and idle diagnostics (P1).** Check the low historical NP/AS memory values, 31–32 s cleanup and Substrate transport cost. Evaluate Prometheus/cAdvisor with a consistent component inventory and no-session baseline; do not relabel old memory integrals as working set. Compare matched zero-gap control, native idle and supported explicit suspend/resume separately. Select longer idle durations after auditing actual platform policies and state fidelity.

**6. Readiness (P0/P2).** Fix and reproduce the CP Git metadata preflight failure offline. Preserve the 10/10 historical functional validation results and define a separate revised validation gate. Do not start formal repetitions until scope, metric contract, pilots, budget and authorization are agreed.

## Decisions for the next meeting

Agree on the canonical research questions, primary platform shortlist, common operation endpoints, resource scope, core metrics, workload selection and idle/suspend semantics. Assign ownership after agreement.

**Status:** proposals only; no experiment launched. The earlier detailed outline remains available in [Git history](https://github.com/Paperpaperdog/Agent_Sandbox/blob/fc889127a80a02874d574b9bf6aeb3e6d8b541d4/research/weeks/week-08-10/post_meeting_feedback_and_action_plan_2026-12-16.md).
