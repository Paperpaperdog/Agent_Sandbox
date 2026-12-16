# Measurement Contract v2 — lifecycle and resource consumption

**Status:** v2-draft.2, 16 December 2026. Discussion specification, not implemented instrumentation. Part 1 defines common rules and lifecycle metrics; Part 2 defines resource consumption. Control-plane, load and reliability families will follow. The frozen v1 experiment is unchanged.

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

**Review gate:** agree on the primary lifecycle set, common readiness/first-command probe, state/reclaim contracts and deadline policy. This is a specification draft, not implemented instrumentation or live evidence. Part 2 extends the contract with resource measurements.

## 9. Resource consumption — scope first (Part 2)

**Purpose (RQ1/RQ3):** measure the cost of serving verified sessions, including idle retention and supported suspension, rather than only the application process. Following KubeCrucible, declare component membership before collecting or summing resource usage. Our session-serving scope includes workload execution, unlike its federation-management-only total.

| Scope ID | Included components | Interpretation |
| --- | --- | --- |
| K — common infrastructure | Kubernetes control-plane components (API server, etcd, scheduler, controller manager) and relevant node/network/runtime services, including kubelet and containerd. | Common services may consume different resources under each framework's load. |
| F — framework management | Required controllers, API/gateway, pool and state/storage services, where present. | Framework-specific management cost. |
| S — session-serving runtime | Workload Pods, executor/runtime and associated sidecars or shared WorkerPods; prepared execution capacity including warm pool members. | Includes the whole shared worker if it cannot be split reliably. Not an isolated per-session cost. |
| B — benchmark instrumentation | Driver, observers, Prometheus and other measurement services. | Account separately; quantify interference. |

**Primary scope: SYS = K + F + S.** Record all required components on control-plane and worker nodes, including required services outside Pods. If a necessary component is outside the monitored testbed, disclose it and treat the full-system result as unavailable until it can be included. B is excluded only when independently identified and non-overlapping. A supplementary measured-node total is an audit, not a substitute for SYS or a sum with SYS.

| Configuration | Runtime membership (S), in addition to K and F |
| --- | --- |
| Native Pod | All session Pod cgroups, including execution support; no dedicated framework controller assumed. |
| Agent Sandbox | Sandbox Pods and policy-retained/prepared pool resources, if enabled. |
| OpenSandbox Batch | Batch workload Pods including their execution support and applicable pool capacity. |
| Agent Substrate | Entire allocated WorkerPods, including shared runtime and Actor execution, plus any required separate execution resources. Do not add Actor cgroups inside these workers. |
| OpenSandbox Fast (if retained) | Required Fastlet/VMM/guest-serving execution cgroups with verified hierarchy. Separate hardware stratum unless aligned. Host VMM RSS alone is not SYS. |

These are membership rules, not a verified live inventory. For each tested configuration, freeze the role mapping, component identity, node, Pod UID, container/cgroup generation, parent/child relation and source in a scope manifest. Prefer complete Pod/worker parent cgroups where available; include separate host-service cgroups without counting any descendants twice. A runtime shim outside a Pod must be included if required and observable. Never sum parent and child cgroups, duplicated exporter targets, per-CPU series plus their total, or shared services once per session. A component that cannot be split is assigned one role with a shared label; its cost is still counted once in SYS.

Report SYS and the K/F/S breakdown when all relevant membership and telemetry are valid. Report a documented partial scope only as a diagnostic, not as the full-system total. The scope is a sum of measured cgroup resource charges, not the physical RAM of the complete machine; kernel/unattributed host overhead is not automatically included. The final cross-platform component inventory and completeness checks require live validation.

## 10. Resource windows and collection

Let W = [a,b) be a declared observation window with duration T = b - a seconds, derived from the common lifecycle events. Use the same window definition for all comparable configurations. Use boundary observations for integration; do not include the next phase's samples in the peak.

| Window | Start / end |
| --- | --- |
| No-session baseline | After platform preparation and stabilization, before any offered session; no logical sessions. Retain the same native pool/cache policy. |
| Acquire / active work | acquire_request to first_probe_pass (acquire); segment_request to segment_checkpoint_pass (active segment). Record other phases separately. |
| Native idle / suspended residence | Previous checkpoint pass to actual return_request (A1); suspended_confirmed to return_request (A2). Observe policy transitions. |
| Return / cleanup | return_request to prior_checkpoint_pass (return); release_request to required reclaim confirmation (cleanup). Record deadline if incomplete. |
| Full session / load window | Acquire offer to required cleanup (or declared terminal/censoring boundary); for B, predeclare the shared load measurement window and drain policy. |

No-session, idle and confirmed-suspended steady windows are the first resource-measurement targets. Short active/transition and dynamic-load windows are eligible only after adequate telemetry coverage is demonstrated. Do not infer their resource cost from a five-second or one-minute average extending into other phases.

**Canonical sources:** kubelet/cAdvisor metrics collected continuously by Prometheus; independent host cgroup v2 probes validate the identities and semantics. CPU uses `container_cpu_usage_seconds_total` (cumulative CPU-seconds); memory uses `container_memory_working_set_bytes` (bytes). Confirm the actual endpoint, labels, cgroup level, CPU series layout and pinned exporter version. For non-Pod cgroups, an equivalent collector must be validated before merging its results. Raw `cpu.stat:usage_usec / 10^6` is a candidate CPU source. A cgroup working-set proxy may use max(0, memory.current - memory.stat:inactive_file), only after validating equivalence to the selected working-set implementation on this testbed. Record the source; never substitute RSS or raw memory.current silently. Working set is an estimate that can include reclaimable memory.

**Sampling and alignment (proposed pilot settings):** target h = 1 s effective sample cadence for steady windows. Confirm the source's actual refresh rate and collector overhead; shorten or change the shared cadence only after validation. Store source sample timestamps and collection timestamps; repeated stale readings are not fresh samples. Use synchronized clocks with measured offset/uncertainty to correlate driver windows and host telemetry; target alignment uncertainty at most h/10. Use a common time grid spanning W with step at most h, including both boundaries. Interpolate counters and gauges linearly only between valid adjacent samples of the same identity, source and continuous membership, no more than 2h apart. No extrapolation beyond observed data or interpolation across missing/invalid samples. Grid-based integration and peaks are estimates at the declared resolution. Use direct boundary sampling for short phases only if independently validated; otherwise mark the phase unavailable.

## 11. Resource metric dictionary

For each included component identity c, let C_c(t) be the cumulative CPU-time counter in seconds and M_c(t) the working-set gauge in bytes. At each aligned time t_i, define M_i as the sum of M_c(t_i) over the declared non-overlapping component set. For complete coverage define:

- D = sum of valid CPU-time increments over component lifetimes within W (CPU-seconds); for fixed membership this is sum of [C_c(b) - C_c(a)].
- I = sum over consecutive grid intervals of (M_i + M_(i+1)) / 2 times (t_(i+1) - t_i) (byte-seconds), integrated piecewise at membership changes rather than across discontinuities.
- P = max of aligned aggregate memory samples inside W (bytes); exclude b. This is a sampled-grid peak estimate, not a true instantaneous peak.

All three quantities are evaluated for a declared scope and window. CPU and memory are separate dimensions; never add them into a single resource score.

| ID / metric | Formula / unit | Reporting |
| --- | --- | --- |
| RC01 — Average CPU usage | 1000 * D / T (mCPU). | Primary; SYS and K/F/S. |
| RC02 — Average working set | I / (T * 2^20) (MiB). | Primary; SYS and K/F/S. |
| RC03 — Sampled peak working set | P / 2^20 (MiB). | Primary; report grid resolution; not sum of individual component peaks. |
| RC04 — CPU time | D (CPU-seconds). | Auxiliary cumulative cost; matched or explicitly stated duration. |
| RC05 — Working-set occupancy | I / 2^30 (GiB-seconds). | Auxiliary cumulative cost, useful for differing idle durations. |
| RC06 — Incremental CPU | RC01_session - RC01_baseline (mCPU). | Primary derived cost; paired baseline estimate. |
| RC07 — Incremental memory | RC02_session - RC02_baseline (MiB). | Primary derived cost; paired baseline estimate. |
| RC08 — Idle CPU saving | RC01_running - RC01_suspended (mCPU). | Conditional RQ3, matched residence windows. |
| RC09 — Idle memory saving | RC02_running - RC02_suspended (MiB). | Conditional RQ3, matched residence windows. |
| RC10 — Relative CPU saving | 100 * RC08 / RC01_running (%). | Secondary; only above calibrated denominator floor. |
| RC11 — Relative memory saving | 100 * RC09 / RC02_running (%). | Secondary; only above calibrated denominator floor. |

1000 mCPU is an average of one fully used logical CPU over W; it is not a request, limit or utilization percentage of the machine. A working-set gauge is not configured memory. Publish requests, limits, effective QoS and warm-capacity policy separately using actual manifests; do not call requested capacity measured consumption. A future requested-resource-time metric, if needed, must use effective scheduling requests and declared residency, not RC04/RC05.

### Baseline and savings rules

For RC06/07, measure the prepared platform with no logical sessions before and after the session window, in the same experiment block and with matching duration and native capacity/cache policy. Define the baseline as the mean of the two valid no-session window averages for that platform. If cleanup leaves unexpected session resources or the baseline cannot be matched, mark the paired estimate invalid and report the raw measurements. Preserve baseline drift and both values. An incremental result is an estimate, not exact per-actor attribution; retain negative differences rather than clipping to zero.

For RC08–11, compare the same platform, workload/checkpoint, state contract, component scope and residence duration, with independently verified keep-running and suspended states. Native A1 is a running reference only if running is confirmed over the matched window. A deliberately configured keep-running control is a separate configuration. Require successful continuation and state verification in the compared session; retain failed attempts and their resource measurements separately. Use absolute differences first. Relative savings are undefined when the running reference is zero or below a positive, predeclared noise/detection floor established during calibration. Report the floor; do not replace undefined ratios with zero or 100%.

Report suspension/resume latency (LC08/09) and verified continuation (LC06) alongside savings. Separately compare cumulative CPU/memory costs from the last verified checkpoint through the next verified return, using matched programmed application gaps and reporting actual durations; include transition costs. Residence-only savings do not establish end-to-end benefit.

## 12. Validity, analysis and migration from v1

- Record component inventory, native state, actual window boundaries, sample count, effective interval, clock uncertainty, counter generation, telemetry gaps and raw evidence. A valid interval has finite nonnegative samples, monotonic CPU counter within one generation and verified component membership; no duplicate/conflicting timestamps or unknown source.
- Primary SYS measurements require full valid coverage of W and complete membership, including boundary brackets and any lifetime transitions. If a stable ancestor counter covers internal churn, use it once. Otherwise require lifecycle evidence and valid first/final counter observations for each contributing lifetime; split at membership changes. Confirmed absence may contribute zero outside a known lifetime; disappearing telemetry is not confirmed absence. Do not bridge counter resets or fill missing samples with zero. If the necessary evidence is absent, mark the full metric unavailable.
- For partial diagnostic results, publish valid duration and coverage = valid duration / T, based on the intersection of valid intervals across all required members for the metric. Use that same valid duration in the denominator, not T; label partial integrals/averages separately. Do not rank platforms using partial-window estimates. Memory peak requires a valid aligned aggregate; invalid data cannot be a peak of zero.
- Aggregate valid per-session/per-run metrics within identical cells; give counts, median/range, mean/SD where useful, and missing/failed outcomes. If summarizing several idle windows per session, sum integrals and divide by their summed valid durations, then use sessions as independent repetitions. For peaks take the maximum observed per-session grid value.
- Store raw time series, scope manifest and extraction version. Use Prometheus for collection and diagnostic plots; compute canonical windows offline. Prometheus rate/increase can extrapolate and adjust resets; do not substitute those estimates for the contract's raw-counter interval arithmetic without versioning the definition.

**Migration:** the [current sampler](https://github.com/Paperpaperdog/Agent_Sandbox/blob/24a27b374385cb0f349626d893ffe981cb10b21d/benchmark/metrics/cgroup_sample.py) reads Pod-level usage_usec and memory.current; [resources.py](https://github.com/Paperpaperdog/Agent_Sandbox/blob/24a27b374385cb0f349626d893ffe981cb10b21d/benchmark/metrics/resources.py) integrates compatible samples. The historical Substrate WorkerPod covers shared execution/runtime, while NP/AS/Batch use workload-oriented Pod cgroups. Therefore v1 CPU-seconds may be normalized within the original measured interval, and v1 memory integrals may be expressed as average memory.current, but neither establishes v2 SYS or working set. Retain the frozen evidence and metric names.

**Diagnostics:** collect usage/RSS/cache and CPU throttling, storage and network signals when needed to explain anomalies. They are not additional primary outcomes in this part; define their exact scope, counters and formulas before using them in comparative results.

## 13. Resource measurement acceptance tests

Synthetic two-component fixture (fixed scope, 10 s; samples at 0, 5, 10 s): total CPU counters for components A and B increase by 2 and 1 CPU-seconds; aligned memory totals are 100, 140, 180 MiB. RC01 = 300 mCPU; RC02 = 140 MiB; RC03 = 140 MiB (b is excluded); RC04 = 3 CPU-seconds; RC05 = 1400/1024 = 1.3671875 GiB-seconds. This deliberately coarse fixture uses h = 5 s; it is not a recommended live scrape interval. If matched baseline averages are 100 mCPU and 60 MiB, RC06/07 = 200 mCPU and 80 MiB. If a matched suspended window averages 120 mCPU and 100 MiB, RC08/09 = 180 mCPU and 40 MiB; RC10/11 = 60% and approximately 28.57%, assuming the reference exceeds the calibrated floor.

Test hierarchy overlap, stale samples, missing boundary, reset, cgroup replacement, confirmed absent versus missing, late membership changes, partial scope, unequal durations, baseline drift and zero/near-zero savings denominators. In a controlled pilot, verify known CPU duty-cycle and touched-memory loads with independent host counters and compare cAdvisor, cgroup and node observations; allocated bytes need not equal working set. Confirm passive collection and repeatability before studying historical low NP/AS usage. A small or similar value is not by itself evidence of a measurement bug.

**Sources:** [Kubernetes resource metrics pipeline](https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/), [cAdvisor Prometheus metric reference](https://github.com/google/cadvisor/blob/master/docs/storage/prometheus.md), [Prometheus query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/), [historical Substrate accounting analysis](https://github.com/Paperpaperdog/Agent_Sandbox/blob/24a27b374385cb0f349626d893ffe981cb10b21d/research/weeks/week-06-07/scenario_a_substrate_accounting_2026-12-11.md), [KubeCrucible reading note](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/1e47aeb2afceba81dd916bc708dcd72022218413/weeks/week-08-10/kubecrucible_paper_review_and_benchmark_lessons.md).

**Review gate:** agree on SYS component completeness, source and effective resolution, matched baseline protocol and validity gates. The 1 s cadence, clock tolerance and scope are proposed pilot settings, not live-validated facts. No telemetry or experimental run has been modified. Next specify control-plane overhead, load/scalability and correctness/reliability in the same contract.
