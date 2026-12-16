# Measurement Contract v2 — Part 1: lifecycle performance

**Status:** v2-draft.1, 16 December 2026. Review before implementation. This document defines common measurement rules and lifecycle metrics for the proposed Agent Sandbox benchmark. Resource, control-plane, load and reliability metric definitions will extend this contract in subsequent parts. It does not revise the frozen v1 experiment.

**Research basis:** [Research framework](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/868f494cc4d1d81400b05bbe426d2a9e6441452f/weeks/week-08-10/research_framework.md) and [existing metrics survey](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/d85c8c7df045cbfd789cc630df26066aa7f9b22d/weeks/week-08-10/existing_metrics_survey.md). KubeCrucible motivates request-to-observed-state timing; Sandman distinguishes acquisition, readiness and first command. Our independent task/state checks extend those endpoints.

## 1. Common measurement rules

- **Unit:** one logical session or evaluation trial; a session may contain multiple execution segments and returns. Each operation has a stable operation ID; the workload manifest supplies segment IDs, expected progress and assertions. No metric depends on Django, 15 steps or four cycles.
- **Primary comparison:** client-observed native framework paths, including required per-request preparation, queueing, transport, polling and verification where included by the endpoint. Shared deployment, image/template preparation and warm-pool creation are separate setup costs; record their policy and cost, never silently move request-specific work outside the timer.
- **Clock:** capture event time at the semantic boundary with a single driver monotonic clock (proposed integer nanoseconds), before logging/serialization. For event a and b in the same clock domain, define d(a,b) = (t_b - t_a) / 10^6 ms. Reject missing, reversed or incompatible timestamps. Remote clocks provide correlation only; measure server execution with its own monotonic duration.
- **Observation:** record the first successful observation of the declared condition, not the API acknowledgement or a guessed internal transition time. Observation/transport delay is included in client latency. Record polling intervals, timeout, observer placement and overhead.
- **Comparability:** same workload/verification contract, preparation/cache class, effective resource configuration, testbed stratum and observation rules within a cell. Native paths may differ; this is part of framework-level performance. Internal diagnostic phases are compared only when their semantics match.

## 2. Common completion contract

Two explicit milestones are needed for acquisition and resume.

**Service ready:** required native allocation/resume has completed and the common replay service answers a successful health/identity check for the expected logical session, with the expected protocol and workload identity. A native Ready flag alone is insufficient. Reuse an adapter's existing probe only if its recorded evidence meets this condition.

**First verified command:** a common, non-mutating command executes through the normal application request path; for example, a portable shell printf of a fresh per-operation nonce. Verify successful exit, exact expected output and target-session identity independently on the client. The service must actually execute the probe without advancing trace progress, changing workspace state or serving a cached answer. The same probe applies to all eligible workloads/platforms. This requires a common probe capability that v1 does not yet expose uniformly.

For an execution segment, require terminal success, exit code 0 and expected completed progress, then independently evaluate all declared checkpoint assertions. For a return, verify the previous checkpoint and logical identity before submitting new work. State scope (workspace/application state versus process/memory state) must be declared; a retained filename alone does not establish process-memory restoration.

## 3. Lifecycle metric dictionary

All latencies below are in milliseconds. Each formula uses d(start,end) defined in Section 1. Event names are **proposed v2 identifiers**, not assertions about current logs.

| ID / metric | Operational definition and formula | Applicability / reporting |
| --- | --- | --- |
| LC01 — Acquisition to ready | d(acquire_request, service_ready). From offered acquisition before queueing/native adapter work to common service readiness. | Per session; diagnostic alongside LC02; RQ1. |
| LC02 — Time to first verified command | d(acquire_request, first_probe_pass). Includes allocation, required connection/readiness and successful common command with output verification. | Primary first-use outcome; all scenarios; RQ1/RQ2. |
| LC03 — Execution to terminal | d(segment_request, terminal_validated). From offered segment request before required transport/submit to observed successful terminal status with strict exit/progress checks. Excludes later independent checkpoint checks. | Per segment; diagnostic for LC05; RQ1. |
| LC04 — Verification latency | d(verify_begin, checkpoint_pass). Starts before the first verification action; ends when every required assertion has passed. Includes required reads, command/health checks and client evaluation. | Per checkpoint and purpose (post-segment or return); diagnostic; RQ1/RQ3. |
| LC05 — Verified segment latency | d(segment_request, segment_checkpoint_pass). From offered execution request to passing the segment's independent correctness checks. | Primary execution outcome; per segment; RQ1. |
| LC06 — Verified continuation | d(return_request, prior_checkpoint_pass). From the new application request after idle to successful re-verification of the previous checkpoint and logical identity, including necessary wake/transport/health. | Primary return outcome; A/C; separate policy configurations; RQ3. |
| LC07 — Return to next verified result | d(return_request, next_checkpoint_pass). Includes prior-checkpoint re-verification and subsequent verified segment, with no unrelated inserted workload. | Secondary end-to-end outcome; compare same next segment/trace; RQ3. |
| LC08 — Explicit suspension | d(suspend_request, suspended_confirmed). Ends when a supported state-preserving suspension is observed and required retained-state evidence is available. | Conditional mechanism metric; A2 only; RQ3. |
| LC09 — Explicit resume to ready | d(resume_request, resumed_service_ready). Includes all request-dependent recovery and required transport until the existing logical session meets the common service-ready condition. | Conditional mechanism metric; A2 only; LC06 is the additional verified-state outcome. |
| LC10 — Logical deletion | d(release_request, logical_deleted). From release request before adapter work to authoritative observation that the old logical identity is deleted/unusable under the declared contract. | Primary lifecycle outcome; RQ1. |
| LC11 — Physical reclaim | d(release_request, reclaim_confirmed). End when all predeclared session-owned execution resources are confirmed reclaimed, under the stated evidence contract. | RQ1; compare only equivalent reclaim guarantees; otherwise report per-platform diagnostic. |

**Endpoint rules:** LC02 includes LC01; LC05 includes LC03 and LC04 plus intervening overhead. LC07 includes LC06. These are nested intervals, not quantities to add. For LC07, immediately submit the same next segment after prior-state checks; report any required intervening work. LC09 starts at the return request (before any recovery actions) for A2; LC06 additionally requires restored-state correctness. Do not equate LC01 with LC02 or LC06 with pure resume time.

For LC10, observe deletion by stable identity/UID or an authoritative terminal deletion state; a successful delete call or an unreachable connection is insufficient. Do not send probes that can recreate or wake the session. For LC11, inventory identities before release and observe their disappearance/cessation using independent lifecycle and host evidence. Record policy-retained storage, warm pool and shared workers separately; do not require destruction of shared infrastructure or claim complete storage release from a vanished Pod. Logical deletion and physical reclaim can occur in either order; both are timed from release_request.

## 4. Diagnostic phases and measurement windows

| Interval / milestone | Collection rule |
| --- | --- |
| Offer to native submit, submit to API acceptance, platform Ready | Record client-observed milestones where exposed; retain queue, setup and scheduling details. API acceptance is not completion. |
| Server execution | Record start/end inside the common replay service for the same operation ID; report elapsed server time separately in ms. Include the declared command range and intentional in-range waits. |
| Transport and health | Record each required connect/proxy/health call using driver timestamps. Do not infer missing phase time as zero. |
| Terminal result observation | Record first valid terminal result; distinguish observed polling delay from true server finish. |
| Suspend and restore | Record native calls, observed state transitions, optional snapshot phases and readiness; only comparable within the declared mechanism/state contract. |
| Cleanup | Observe logical deletion, execution resource disappearance and physical reclaim evidence independently where feasible. Retain the observation order and delay; do not subtract unrelated or overlapping phases. |

Client execution duration minus server execution duration is a residual including dispatch, transport, polling and other overhead, not a pure network measurement. Use duration differences only when server execution is demonstrably contained in the client interval. Otherwise report the two durations independently.

## 5. Idle and suspension protocol (Scenario A; reusable for C)

| Mode | Required procedure |
| --- | --- |
| A0 — matched zero-gap control | After each successful checkpoint, perform the same applicable client transport handling and prior-checkpoint re-verification as A1, with zero programmed wait. Record actual gap; do not assume it is exactly zero. |
| A1 — native idle | Start the application idle interval at previous verified completion. Schedule return after declared duration D; observe actual return_request and scheduling lateness. No workload calls, forced suspend/resume or pre-return wake/health probes. Passive observers must not activate the sandbox. |
| A2 — explicit mechanism | Use only eligible mechanisms with a declared state contract. Suspend the existing session, confirm suspension, then wait D from suspended_confirmed. Issue the return/resume request, confirm readiness and re-verify prior state before new work. |

Application idle duration (s) = elapsed time from previous checkpoint completion to actual return request. Confirmed suspended residence (s) = elapsed time from suspended_confirmed to return_request in A2, provided no intervening wake is observed. Publish both requested and realized durations. A2's total application idle includes suspension and can exceed D; compare matched residence windows for resource savings and use a matched application-gap control when evaluating full lifecycle cost. Never interpret a shorter resource window as a saving.

In A1, record whether a native transition was observed within the window. No observed transition is a result, not a zero-millisecond suspension. Unsupported mechanisms are N/A; native expiry or recreation cannot be treated as equivalent suspend/resume. Do not increase D blindly before the capability/timeout audit.

## 6. Outcome, validity and aggregation

| Rule | Required handling |
| --- | --- |
| Deadline | Set per-operation deadlines in the experiment manifest before the run; same logical deadline across compared configurations. Start at the offered request, including queueing; retries follow the declared policy and remain in the latency. |
| Successful operation | The required endpoint is independently observed before its deadline and identity/state evidence is valid. Only then derive its success latency. |
| Failure or timeout | Retain attempted operation, outcome/error, elapsed-to-failure or censoring time and evidence. No successful latency is fabricated. A later success after deadline is recorded separately as late. |
| Unsupported / missing | Distinguish unsupported capability (N/A), unavailable telemetry or invalid evidence, and measured zero. Missing required evidence prevents a successful verified endpoint. |
| Run outcome | Preserve successful operation measurements from failed sessions with session outcome attached; report all offered attempts and counts. Session success additionally requires declared final verification and cleanup. Do not silently drop failed runs. |
| Aggregation | Group by platform/configuration, workload, scenario, mode, preparation, resources and contract version. Show independent session/run samples, median, range and mean/SD with n where useful. For A returns, predeclare gap 1 as primary and treat later gaps as correlated within-session diagnostics. Do not use p95/p99 as stable estimates from five sessions. |

For a pilot, five independent scheduled attempts per comparable cell is a starting point, not a guarantee of statistical power. Report failure/timeout/incomplete counts beside latency distributions. The full reliability denominator and load-analysis rules will be specified in their metric families.

## 7. Event schema and existing-driver migration

Required event fields: contract_version, run_id, logical_session_id, operation_id, parent_operation_id (if nested), attempt_id, segment_id/checkpoint_id (when applicable), event_name, clock_domain, t_mono_ns, outcome, and evidence reference. Record platform-native IDs, timestamps and raw results in the evidence payload. An operation ID binds its start, completion and failure evidence; an event must not be matched by nearest timestamp alone.

The [current Driver](https://github.com/Paperpaperdog/Agent_Sandbox/blob/de83b87090c9beffe420f79de3187d9a6612824e/benchmark/scenarios/scenario_a.py) and [adapter protocol](https://github.com/Paperpaperdog/Agent_Sandbox/blob/de83b87090c9beffe420f79de3187d9a6612824e/benchmark/adapters/base.py) provide the starting point.

| v1 event/metric | Required v2 change |
| --- | --- |
| acquire_begin / acquire_end | Adapter return conditions differ. Add common service-ready and first verified command evidence, with offer-time start. |
| common_first_exec_latency | Includes trace hash checking, sampling/observations and first replay before separate verification. Preserve historical meaning; use LC02/LC03/LC05 for new distinct measurements. |
| replay_submit / replay_terminal | Submit event currently follows adapter submission; terminal event can precede strict exit/progress validation. Record segment_request before submission and terminal_validated only after strict checks. Deadline includes submission/queueing. |
| verify / verify_cycle_*_end | Record verify_begin and checkpoint_pass only after all checks pass; distinguish post-segment from prior-state verification. |
| post_idle_checkpoint_verification_latency / post_idle_to_next_replay_completion | Use explicit return_request; latter v1 endpoint is next replay terminal, not next verified result. Do not relabel old values LC07. |
| sandbox_suspended / sandbox_resumed | Add request/observed-state/probe milestones. Existing explicit path ensures transport before resume; audit and separate required transport and actual resume to avoid premature wake. |
| cleanup_end / release | Combined cleanup and evidence; add independent logical_deleted and reclaim_confirmed events. An adapter returning without error is not proof of reclaim. |
| EventRecorder | Capture boundary timestamp once and persist it unchanged; retain clock domain and correlation IDs. Current in-memory and recorder timestamps are sampled separately. |

Platform adapters keep native creation, execution and release mechanisms. A v2 common probe/observer contract must be validated on each platform; no new API capability is assumed to exist. Historical v1 results remain unchanged.

## 8. Acceptance tests before implementation freeze

Example fixture (seconds on one synthetic driver clock): acquire_request 0.000, service_ready 0.800, first_probe_pass 1.000, segment_request 1.200, terminal_validated 2.100, verify_begin 2.150, segment_checkpoint_pass 2.400; return_request 245.400, prior_checkpoint_pass 245.900, next_checkpoint_pass 247.000; release_request 247.100, logical_deleted 248.000, reclaim_confirmed 249.100. Expected LC01/02/03/04/05 = 800/1000/900/250/1200 ms; LC06/07 = 500/1600 ms; LC10/11 = 900/2000 ms. Actual idle = 243 s. LC08/09 are N/A for this native-idle fixture.

- Test exact endpoint arithmetic, boundary deadlines, retries, failed terminal status, failed assertions, missing/duplicate events, wrong session identity, incompatible clocks and unavailable reclaim evidence.
- Validate a second workload manifest with different segment counts using the unchanged metric extractor.
- Cross-check recorded timings and actual state transitions in a small authorized pilot; verify passive observation does not wake the sandbox and compare observer/polling overhead.

**Review gate:** agree on the primary lifecycle set, common readiness/first-command probe, state/reclaim contracts and deadline policy. This is a specification draft, not implemented instrumentation or live evidence. Next define CPU/memory, component scopes, resource windows and baseline/incremental cost with equally explicit rules, then management, load and correctness/reliability metrics.
