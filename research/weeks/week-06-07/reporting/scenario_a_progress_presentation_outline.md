# Weeks 6–7 | From Benchmark Design to Experimental Validation

**Project:** Agent Sandbox Lifecycle Churn — Scenario A  
**Audience:** Research supervisors and collaborators  
**Deliverable:** Detailed English presentation outline and figure-production brief (15 main slides + appendix).  
**Evidence baseline:** Repository snapshot [8202711ea6ddd36c3d40c0bd5288dd16eee59e65][snapshot]. This is a reporting snapshot, not an experimental execution revision.  
**Status at this snapshot:** Five platforms functionally validated; 10/10 final validation cells PASS; aggregate gate PASS; formal repeated evaluation not yet launched.

**Previous presentation:** [Week 5 — Reusing existing agent workflows][week5]. Continue its narrative and visual language; do not repeat the full upstream survey.

## Presentation objective and editorial rules

Tell a research story rather than a chronological engineering log: achievements → design contributions → experimental methodology → completed experiments → observed behavior → threats to validity → concrete improvements and next research decisions.

The central question is: **How do sandbox lifecycle policies affect correct continuation latency and idle resource cost for intermittent, stateful agent workloads?**

- Main slides must not display experiment execution dates, reservation IDs, deployment schedules, wall-clock timestamps, or commit-by-commit development history. Retain scientific quantities (idle duration, latency, resource integrals, sample counts) and evidence identifiers in source notes/appendix.
- Label measured observations as **PRELIMINARY VALIDATION — ONE SESSION PER PLATFORM–MODE CELL**. The final validation matrix contains ten sessions, not ten repeated measurements per platform. Three idle windows within one session are correlated.
- Distinguish **implemented/validated**, **observed**, **hypothesized**, and **proposed**. A gate PASS establishes functional acceptance and provenance, not statistical significance or complete comparability.
- Use the reconstructed public workload label; never claim digest equivalence to the inaccessible upstream Artifact Registry artifact.
- Treat native policy as an experimental variable, not a feature to force into alignment. Separate native idle, explicit suspend/resume, and sensitivity studies.
- Do not pool VM and bare-metal data or rank resource measurements with incompatible accounting scopes.
- Use "design contributions" or "methodological contributions"; no claim of novelty relative to all prior literature without a dedicated related-work assessment.
- The current milestone did not complete the exact upstream SWE-perf harness reproduction or a full EvoCode-Bench Oracle example. The main workload reuses recorded execution and adopts cumulative verification semantics; it is not two workloads.
- Keep the existing validated runtime, config, and gates immutable. Proposed follow-up experiments must be versioned separately and discussed before formal data collection.

## Figure production conventions (apply to every slide)

All figure IDs below are **PLANNED ASSETS**, not files that already exist. Store generated figures under this reporting directory in **figures/**. Each slide specifies the intended composition, exact labels, data and prohibited interpretations. Generate them individually in a consistent visual system later.

- Use a 16:9 presentation grid consistent with the Week 5 deck: light/white background, dark navy typography, restrained academic style, clear title hierarchy, generous whitespace, clean flat vector diagrams.
- Suggested common palette: navy #19334F (text / architecture), blue #4276A8 (replay / VM / existing implementation), green #27845B (verification / PASS), amber #C98B2B (idle / caution), slate #687887 (transport / baseline / supporting components), orange #B95F35 (bare-metal stratum); gray dashed outlines for proposed or unavailable elements. Encode meaning with labels/shapes as well as color.
- Prefer editable SVG for schematic figures, native table/text for dense facts, and reproducible vector charts from the numeric tables in this document. Provide PNG exports at 2x resolution if needed. Avoid stock illustrations, photorealistic servers, ungrounded logos, gradients, decorative 3D and dense legends.
- Maintain platform order throughout: Native Pod, Agent Substrate, SIGs Agent Sandbox, OpenSandbox Batch, OpenSandbox Fast. Use consistent names and abbreviations (NP, Substrate, AS, Batch, Fast).
- Separate strata visually with panel headings and spacing; do not create a shared resource ranking. For all actual charts label units, sample count, mode, stratum, and accounting scope. Do not invent error bars or boxplots from a single session. Use the actual observed points, not synthetic samples. Use zero-based scales where bars represent magnitudes. Use independent panels for different units.
- Use diagram boxes with short labels; place longer technical explanations in slide text/speaker notes. The asset filenames and figure IDs form the production queue. Multiple figures on a slide may be composed as one asset with clearly labeled panels.
- All numeric source tables are embedded at the corresponding slide, so figure generation does not require guessing or extracting numbers from an image. Values are rounded for display only; original event logs remain authoritative.

---

# PART I — ACHIEVEMENTS

## Slide 01 — Progress Summary: From Design to Validation

**Purpose:** Establish the change in research maturity since Week 5 and show the principal achievements.

**Suggested slide subtitle:** One shared workload, five integrated platforms, a complete live-validation gate.

### On-slide content

| Week 5 proposal | Current implementation and evidence |
| --- | --- |
| Select SWE-perf execution and EvoCode-Bench verification semantics | Reconstructed, digest-pinned shared workload |
| Design cumulative verification | Implemented trace-specific application and execution-state checks |
| Propose a common driver and initial adapters | Implemented common driver and all five adapters |
| Plan Native Pod and Substrate pilots | Validated reference and native-idle modes across all five platforms |
| Propose lifecycle and performance metrics | Implemented event, latency, resource and reclamation recording |

**Headline achievements:** 1 unified workload · 5 platform adapters · 10/10 final live validation cells PASS · aggregate gate PASS. Supporting engineering evidence: 198 offline tests passed at authorization-tool baseline. Formal repeated evaluation is pending.

**Design contributions to introduce:** trace-driven intermittent execution; correctness-aware continuation; policy-aware lifecycle observation; unified, auditable evaluation of heterogeneous runtimes.

### Speaker notes

The original milestone was a reference replay and a two-platform pilot. We exceeded the integration scope, while upstream artifact reproduction and full Oracle demonstration remain incomplete. The ten cells are functional validation, not a performance ranking. The 198-test suite is an offline engineering result; it is not a set of live experimental sessions.

### Figure brief — F01 (figures/F01_progress_summary.svg)

- Type: horizontal research-maturity diagram with three stages: Proposed design → Implemented framework → Live validation.
- Put the four headline achievements in a compact row, with the aggregate PASS label connected to the validation stage. Add a distinct outlined "Formal evaluation — pending" next-step block.
- Use a small Week 5 vs current comparison table beside/below the diagram, not a timeline with dates.
- Do not imply that all planned upstream reproduction tasks or the formal campaign are complete.

**Takeaway:** We turned a proposed Scenario A into an implemented and validated five-platform benchmark.

**Evidence:** [Week 5 presentation][week5]; [implementation plan][plan]; [benchmark README][readme]; [aggregate gate][aggregate]; [offline tests][offline-tests].

---

# PART II — DESIGN AND IMPLEMENTATION

## Slide 02 — Workload Reconstruction and Portability

**Purpose:** Explain the artifact-access and portability problem, the solution, and why all five platforms now share an experimental input.

### On-slide content

| Problem | Implemented resolution | Research relevance |
| --- | --- | --- |
| Canonical SWE-perf prebuilt image inaccessible (registry IAM) | Extract recorded commands from a public SWE-bench trajectory and reconstruct the task image | Reproducible, accessible input |
| Replay completion alone insufficient | Extend the replay Status API with exit status and completed-step fields | Strict execution acceptance |
| Fast guest initialization requires nc | Add only netcat-openbsd to the preceding status-API image | Minimal shared compatibility layer |
| Potential divergence across platforms | Pin the final OCI digest and verify the trace hash at runtime | Common input and provenance |

**Frozen workload:** django-11099; 15 recorded steps; four contiguous chunks (1–4, 5–8, 9–12, 13–15); no live LLM inference; internal replay sleeps disabled. All final cells use the same published GHCR image and runtime trace SHA-256.

**Explicit caveat:** The rebuilt artifact is not proven identical to the inaccessible canonical SWE-perf digest. The final derivative adds netcat-openbsd; the status API shim and runtime trace are unchanged from its immediate GHCR parent.

### Speaker notes

The execution content comes from recorded SWE-perf/SWE-bench agent commands, not a newly invented synthetic workload. The generator and trace derivation are pinned; the rebuilt image was tested, rather than merely published. We preserve the default four-cycle partition used in the upstream Substrate benchmark. Fixed commands remove live inference variation, but do not guarantee deterministic timing or external effects. Explain why the Fast compatibility fix was applied to the common artifact, not only to Fast: otherwise image content becomes an uncontrolled variable. Avoid claiming exact upstream image reproduction.

### Figure brief — F02 (figures/F02_workload_reconstruction.svg)

- Type: left-to-right artifact lineage with an upper blocked branch.
- Left: "Canonical SWE-perf image" → "Registry IAM: unavailable" (dashed stop, no implication that we downloaded it).
- Actual path below: "Public SWE-bench trajectory" → "15-step extracted trace + task environment" → "GHCR rebuilt image" → "+ Strict Status API" → "+ netcat-openbsd" → "Shared pinned image 12fbe34d…".
- Show a small trace strip [1–4] [5–8] [9–12] [13–15] flowing unchanged into the final status-API and nc derivatives. Label trace SHA prefix 67e2693c… and final image digest prefix 12fbe34d….
- End with five small platform labels (not five distinct workload images). Highlight "same artifact; different adapters."
- Footer: "Public reconstruction; not canonical-digest equivalent." Do not depict the nc layer as changing the recorded commands or Django workspace.

**Takeaway:** We established a reproducible shared workload despite artifact access and runtime compatibility constraints.

**Evidence:** [SWE-perf source][sweperf]; [step inventory][steps]; [image verification][image]; [benchmark README][readme]; [frozen config][config].

---

## Slide 03 — Trace-Specific Cumulative State Verification

**Purpose:** Demonstrate the correctness-aware design contribution with the actual Django task, not a generic assertion example.

### On-slide content — checkpoint contract

| Checkpoint | Steps | Actual action / expected application state | Expected replay progress |
| --- | --- | --- | ---: |
| V1 | 1–4 | Inspect code; edit_file.py exists; reproduce_issue.py absent; original validator regex present | 4 |
| V2 | 5–8 | Create reproducer and patch validator; both helper scripts exist; patched regex present and old regex absent; functional check passes | 8 |
| V3 | 9–12 | Continue reproducer checks; both helpers and patched validator remain valid; repeat still-active functional checks | 12 |
| V4 | 13–15 | Final inspection and intentional helper removal; edit_file.py and reproduce_issue.py absent; patch and functional behavior retained | 15 |

Actual change in django/contrib/auth/validators.py:

    Before: regex = r'^[\w.@+-]+$'
    After:  regex = r'\A[\w.@+-]+\Z'

| Input to ASCIIUsernameValidator after patch (V2–V4) | Expected result |
| --- | --- |
| alice | Accepted |
| alice followed by a newline (alice\n) | Rejected |

The implemented verifier includes path/content checks, host-side regex semantics, an in-sandbox Django validator check, and replay-server progress. It distinguishes application_state_loss, replay_server_state_loss, and transport_failure. The checkpoints cover observable task state, not arbitrary memory or full Django test-suite correctness.

### Speaker notes

Explain that a successful HTTP job or sandbox readiness response does not prove that the earlier user work survived. We adopt EvoCode-Bench's idea of cumulative checks, but implement our own trace-specific contract. "Cumulative" means all still-valid prior requirements: the intentional deletion in C4 is expected, not a regression. The replay server maintains progress in memory; a filesystem-preserving restart may still lose that state and prevent correct continuation. Re-verify the same checkpoint immediately after idle and before submitting the next chunk. The actual in-sandbox validator check is more meaningful than just checking that a text replacement exists.

### Figure brief — F03 (figures/F03_django_checkpoints.svg)

- Type: four-column state-evolution schematic with C1–C4 headers and step ranges. Each column has a small workspace/file state card, a verification badge V1–V4, and replay progress.
- Use simple file icons for edit_file.py and reproduce_issue.py; absent/removed files shown with a dashed outline and clear "not created yet" or "intentionally removed" label. Keep the patch visible in V2–V4.
- Show a focused code-diff inset with the exact two regex lines above, and the two functional input/result rows. Escape the visible backslash-n literally.
- Add a lower band: "Application state | Replay progress | Transport status".
- Optional arrow from V1/V2/V3 to a "Re-check identical checkpoint after idle" loop; do not imply V1's old regex requirement still holds after C2.
- Use readable labels rather than an exhaustive assertion list. Full assertions belong in Appendix A.

**Takeaway:** Correct continuation requires preserved application state and replay progress, not simply a responsive sandbox.

**Evidence:** [step inventory][steps]; [assertion manifest][manifest] (historical specification; contains draft provenance fields); [implemented Django verifier][verifier]; [Scenario A driver][driver]; [EvoCode-Bench source][evocode].

---

## Slide 04 — Unified Benchmark Framework and Platform Adapters

**Purpose:** Show what has actually been implemented and distinguish shared protocol logic from platform-specific integration.

### On-slide content

| Shared implementation | Platform-specific implementation |
| --- | --- |
| Recorded workload and execution ranges | Acquire sandbox using native API |
| Common orchestration and correctness checks | Connect/execute/read workspace using native transport |
| Logical timing/event definitions | Observe native lifecycle and identity |
| Reference and native-idle protocol | Read available resource counters |
| Acceptance evaluation and artifact records | Release and verify platform-specific physical reclaim |

| Platform | Adapter's native path |
| --- | --- |
| Native Pod | Kubernetes Pod create/execute/delete |
| Agent Substrate | Actor and WorkerPool APIs; actor execution via platform transport |
| SIGs Agent Sandbox | Sandbox custom resource, controller-managed Pod and exec |
| OpenSandbox Batch | OpenSandbox SDK + BatchSandbox |
| OpenSandbox Fast | OpenSandbox SDK + Firecracker template/runtime |

### Speaker notes

The common driver is platform-agnostic at the logical-operation level: acquire → replay → verify → idle/re-verify → release. Each adapter implements native acquisition, transport, lifecycle observation, resource collection, and cleanup. The driver validates job status and cumulative state, records monotonic timings, and passes results to acceptance evaluation. This enables apples-to-apples logical operations without artificially making all platforms use the same runtime policy. Shared API semantics do not imply identical measurement scope.

### Figure brief — F04 (figures/F04_unified_framework.svg)

- Type: layered architecture diagram, main reading direction top to bottom.
- Top: "Recorded trace replay" + "Cumulative state verifier" feeding a central "Scenario A common driver" box.
- Inside the driver: Acquire · Replay · Verify · Native idle · Re-verify · Release.
- Beneath: common adapter interface fan-out to exactly five platform adapters. Under each show its actual object/API (Pod; Actor/WorkerPool; Sandbox CR; BatchSandbox/SDK; Firecracker template/SDK).
- Side rail: native lifecycle events, resource samples and phase timings returned to an event recorder; bottom layer: raw artifacts → acceptance evaluator → validation gates.
- Use dashed borders or small labels to distinguish platform-specific implementations from shared components. Do not depict identical runtime internals or a forced suspend operation.

**Takeaway:** Common workload and evaluation logic are decoupled from heterogeneous native lifecycle and resource interfaces.

**Evidence:** [benchmark README][readme]; [driver][driver]; [adapters][adapters]; [acceptance evaluator][acceptance].

---

# PART III — EXPERIMENTAL METHODOLOGY

## Slide 05 — Experimental Setup and Environment Strata

**Purpose:** State exactly which experimental variables are controlled and which are not.

### On-slide content

| Common parameter | Configuration |
| --- | --- |
| Testbed | Grid'5000, Rennes, paradoxe |
| Workload | django-11099, shared OCI image and trace hash |
| Replay partition | 4 + 4 + 4 + 3 steps |
| Workload resource target | 2 vCPU / 4 GiB; 2 GiB disk where supported/configured |
| Idle intervention | Three requested 243 s windows; no forced suspend |
| Concurrency | One workload session at a time |
| Driver environment | CPython 3.14.11; locked dependencies; OpenSandbox SDK 1.3.0 |

| Stratum | Platforms | Setup / placement |
| --- | --- | --- |
| VM | Native Pod, Substrate, Agent Sandbox, Batch | EnOSlib, one physical host with 8 vCPU/16 GiB control-plane VM and 8 vCPU/16 GiB worker VM; all four final workload sessions pinned to the same worker |
| Bare metal | Fast | Single-node bare-metal Kubernetes validation; KVM/Firecracker/XFS; prebuilt template from the shared image |

**Controls with remaining differences:** Substrate worker requests 2 CPU / 4 GiB, limits 3 CPU / 6 GiB; Batch main requests equal limits, but Pod QoS remains Burstable because of its BestEffort execd-installer init container. NP and AS workload Pods are Guaranteed. Do not equate workload targets with identical effective runtime allocations.

### Speaker notes

The two environment strata are a deliberate feasibility choice, not a fully matched five-platform hardware comparison. Fast required suitable host virtualization and storage support in our setup. The workload and logical protocol are common; the VM stratum controls placement, but Fast has a different host and software stack. A comparison of VM against bare-metal performance cannot isolate framework effects. Future matched-environment baselines address this limitation.

### Figure brief — F05 (figures/F05_environment_strata.svg)

- Type: two aligned infrastructure panels with a "same workload + same experiment protocol" banner above.
- VM panel: one physical host boundary containing CP VM and worker VM (8 vCPU / 16 GiB each). Place the four platform names in the worker as alternative sequential sessions; do not show simultaneous workloads or claim all control-plane services run on the worker.
- Bare-metal panel: one physical host with Kubernetes, KVM/XFS prerequisites, and a Firecracker microVM labeled Fast. Show template prepared before session acquisition.
- Bottom strip: 2 vCPU / 4 GiB target, one session at a time, same image/trace, resource-control caveat.
- Visually separate the strata. Label "within-stratum placement aligned; cross-stratum infrastructure differs."

**Takeaway:** Workload-level comparability is established; environment comparability is currently stratum-specific.

**Evidence:** [frozen config][config]; [VM validation analysis][vm-analysis]; [Fast validation analysis][fast-analysis]; [measurement contract][measurement].

---

## Slide 06 — Controlled Reference and Native-Idle Experiments

**Purpose:** Explain the two actual validated experiment modes and why native policy must remain observable.

### On-slide content

| Reference mode | Native-idle mode |
| --- | --- |
| Acquire → C1/V1 → C2/V2 → C3/V3 → C4/V4 → release | Acquire → C1/V1 → idle/re-check V1 → C2/V2 → idle/re-check V2 → C3/V3 → idle/re-check V3 → C4/V4 → release |
| Four replay cycles | Four identical replay cycles |
| Four checkpoint verifications | Four after-replay checks + three after-idle checks = seven |
| Zero extra idle | 3 × 243 s requested idle = 729 s |
| Establish expected continuous execution | Observe native behavior during inactivity and verify continuation |

During each idle window:
- Stop workload requests and status polling; pause client transport where relevant.
- Observe native lifecycle and resource counters passively through control plane/host; avoid probes that wake the workload.
- Do not issue forced suspend/resume or perform a pre-verification warm-up.
- At the end, re-establish required transport and re-verify the previous checkpoint before any new replay.

**Important distinction:** 243 s is the previously selected literature-derived tool-gap/estimated cross-turn idle median, not a platform eviction timeout or a recovered semantic user-turn duration.

### Speaker notes

We implement the proposal from Week 5 rather than invent a new idle duration. The experimental variable is inactivity under the deployed native policy. Different platforms may keep running, suspend, or reclaim; these outcomes should be observed, not normalized away. The existing reference is a continuous-execution correctness baseline, not a perfectly operation-matched latency control: it has four checks, whereas idle has seven. Do not subtract only 729 s from the total mode difference and call the residual pure recovery overhead. An additional matched zero-gap control is proposed on Slide 14.

### Figure brief — F06 (figures/F06_reference_vs_native_idle.svg)

- Type: two horizontal protocol lanes, non-time-proportional; label "schematic, not to scale".
- Top lane: Acquire, four blue C1–C4 replay boxes (ranges 1–4, 5–8, 9–12, 13–15), four green verification diamonds V1–V4, Release.
- Bottom lane: same sequence, but insert an amber 243 s idle box and an outlined green re-check of the preceding V after C1, C2, C3 only. After C4 no idle. Use enough horizontal room to avoid clipping labels.
- Add a bracket across one idle transition: "no workload interaction; passive observation only", followed by "re-verify before new work".
- Label bottom captions "4 checks" and "7 checks; 3 × 243 s extra idle". No forced suspend symbol in the native-idle lane.
- Add a small inset distinguishing "continuous baseline" from "future operation-matched control" without showing the latter as already run.

**Takeaway:** The same recorded work is evaluated under controlled continuous and intermittent execution, without imposing a lifecycle policy.

**Evidence:** [Week 5 protocol][week5]; [driver][driver]; [measurement contract][measurement]; [idle-duration evidence][idle-paper].

---

## Slide 07 — Metric Design: What Exactly Are We Measuring?

**Purpose:** Define the observables precisely and connect them to the research question.

### On-slide content

| Metric | Measurement boundary / meaning |
| --- | --- |
| Acquire latency (s) | Common acquire phase start to completion/readiness returned by adapter; not complete platform installation or template construction |
| First-cycle completion latency (s) | Acquire completion to first replay terminal result (common_first_exec_latency); not first instruction start |
| Replay-cycle latency (s) | Common replay phase for the specified command range |
| Verified continuation latency (s) | Idle end to completion of re-verification of the previous checkpoint; includes necessary transport and health checks |
| Time to next replay completion (s) | Idle end through previous-checkpoint verification and completion of the next replay; separate composite |
| Idle CPU-seconds | Difference of cumulative CPU counter over valid sampled intervals |
| Idle memory GiB·s | Memory use integrated over valid sampled intervals; not peak memory or provisioned capacity |
| Lifecycle and continuity | Passive observed states, identity, placement and transitions; assertion results and replay progress |
| Cleanup latency (s) | Driver release phase including platform-specific logical deletion and physical reclaim checks |

**Primary follow-up endpoint:** C1→C2 post-idle checkpoint verification. Later two gaps are supplementary within-session observations. Use monotonic time for durations and wall time only for event correlation.

**Resource metrics:**

    CPU cost = CPU_counter(t_end) - CPU_counter(t_start)
    Memory cost = integral of memory_GiB(t) dt over the valid observation span

Record source, identity, coverage, missing samples, and counter resets; unavailable is not zero. Distinguish logical deletion from physical resource reclamation. For shared runtime, reclamation of a session does not imply teardown of the whole worker/pool.

### Speaker notes

A user-facing continuation metric includes real platform API/transport and our correctness checks. It is not pure resume or snapshot restoration latency. The resource metrics quantify measured usage during inactivity, not scheduler reservations or total system cost. The benchmark has a common logical contract, while adapters expose different observation sources. Correctness is an independent acceptance gate; do not use fast but incorrect sessions as performance successes.

### Figure brief — F07A (figures/F07A_metric_boundaries.svg)

- Type: horizontal annotated phase timeline: Acquire → first replay terminal → prior Verify → Idle → Transport/health (where relevant) → Re-verify → Next replay terminal → eventual release.
- Brackets identify acquisition, first-cycle completion, verified continuation (idle end to re-verify end), composite follow-up, and cleanup. Use separate subpanels for readability if necessary.
- Emphasize the green verified-continuation bracket; start exactly at idle end, not at suspend request or next replay start.
- No numeric data in this explanatory diagram. Do not label checkpoint latency as "restore latency".

### Figure brief — F07B (figures/F07B_idle_integral_and_reclaim.svg)

- Type: two conceptual plots and a cleanup schematic, explicitly marked "illustrative, not measured data".
- CPU panel: cumulative CPU-seconds line with t0/t1 and delta bracket. Memory panel: sampled memory GiB trace with shaded area and GiB·s label.
- Cleanup schematic: API delete → logical object gone → verify corresponding runtime resource absent. Use distinct logical and physical check labels.
- Do not imply that cgroup memory, VMM RSS, and guest allocation are identical metrics.

**Takeaway:** Our benchmark measures correct continuation latency, idle cost, observed policy, and verified cleanup rather than API responsiveness alone.

**Evidence:** [driver][driver]; [measurement contract][measurement]; [acceptance evaluator][acceptance].

---

# PART IV — COMPLETED EXPERIMENTS AND OBSERVATIONS

## Slide 08 — Completed Experiments and Validation Results

**Purpose:** Present concrete experimental evidence and the acceptance gate, not a chronological run log.

### On-slide content — completed experiment types

| Experiment | Purpose | Evidence |
| --- | --- | --- |
| Continuous reference replay and initial NP/Substrate pilots | Establish state contract and validate the first shared-driver path | Passed; historical artifacts retained |
| Five-platform reference validation | Execute the full trace continuously | 5/5 PASS |
| Five-platform native-idle validation | Verify all prior checkpoints before continuation | 5/5 PASS |
| Aggregate validation | Check completeness, preserved evidence and cross-stratum code provenance | PASS |

### Actual final validation matrix

| Stratum | Platform | Reference | Native idle |
| --- | --- | --- | --- |
| VM | Native Pod | PASS | PASS |
| VM | Agent Substrate | PASS | PASS |
| VM | SIGs Agent Sandbox | PASS | PASS |
| VM | OpenSandbox Batch | PASS | PASS |
| Bare metal | OpenSandbox Fast | PASS | PASS |

**Actual totals from the ten final event streams:**

- 10/10 run_success; 10/10 runtime trace hashes verified; 10/10 logical deletion and physical reclaim reported true.
- 40 completed replay cycles (4 per cell), 55 protocol checkpoint verifications (5×4 reference + 5×7 idle), and 15 idle windows (5×3).
- All 15 idle windows have valid CPU and memory integrals and 1.0 CPU/memory coverage ratios over their sampled spans; no skipped intervals or identity changes in these recorded integrals.
- VM stratum gate 8/8 PASS; bare-metal stratum gate 2/2 PASS; equivalence-aware aggregate campaign gate PASS.
- 198 offline tests passed separately; formal repeated sessions at snapshot: 0/50 scheduled.

### Speaker notes

These are full workload sessions rather than simple deployment smokes. The final ten cells share the frozen artifact and contract; all completed four chunks and their mode-specific check schedule. Distinguish earlier pilots/retries, which are valuable debugging evidence, from the final validation matrix. There is only one final observation per platform/mode. Acceptance is not a statistical test. The scope of physical reclaim differs by platform; explain that on Slides 11 and 13.

### Figure brief — F08 (figures/F08_validation_matrix.svg)

- Type: native-style 5-row × 2-mode matrix, with VM rows grouped in blue and Fast row separated under bare-metal heading. Every cell green check + PASS text.
- Right side/bottom: 10/10, 55 checkpoint verifications, 15 idle windows; aggregate PASS. Optional small 40 replay cycles label.
- Use a separate caption "Validation only — one session per cell; formal repetitions pending." No empty/formal slots may be filled with green checks.
- No experiment timestamps, OAR IDs, or historic attempts in the matrix.

**Takeaway:** All five platforms completed and correctly continued the shared stateful workload under the frozen validation protocol.

**Evidence:** [VM gate][vm-gate]; [Fast gate][fast-gate]; [aggregate gate][aggregate]; [VM raw sessions][vm-raw]; [Fast raw sessions][fast-raw]; [offline tests][offline-tests].

---

## Slide 09 — Observation 1: Native Idle Does Not Necessarily Mean Suspended

**Purpose:** Present the most important lifecycle observation and its implications for the research design.

### Actual observation

| Platform | Recorded behavior during the three idle windows | Automatic suspension observed? |
| --- | --- | --- |
| Native Pod | Pod Running | No |
| Agent Substrate | ACTOR_STATE_RUNNING; deployed policy client-explicit SuspendActor only | No |
| SIGs Agent Sandbox | Pod Running; NotSuspended | No |
| OpenSandbox Batch | Workload Pod Running; BatchSandbox status Succeed | No |
| OpenSandbox Fast | Sandbox Ready; host Firecracker VMM alive | No |

**Interpretation:** In the tested versions/configurations and requested 243 s windows, no automatic suspend transition was observed. This is a policy observation, not proof that any platform never suspends, and not a test of all advertised lifecycle capabilities.

| Hypothetical policy trade-off | Keep running | Suspend / restore |
| --- | --- | --- |
| Resource occupancy during inactivity | Potentially persistent active resources | Potentially reduced active resource cost; snapshot storage remains |
| Follow-up | Potentially lower recovery latency | Potentially additional restore overhead |
| State fidelity | Still requires verification | Requires post-resume verification |

The right-hand trade-off is a hypothesis/mechanism comparison, not measured suspend/resume results.

### Speaker notes

Different native policies are legitimate research variables. The current native-idle experiment should not be changed to force all frameworks to suspend. Substrate's observed deployment explicitly has auto_suspend_on_idle=false; extending idle alone is not expected to create a transition for that policy. First audit supported capabilities and trigger conditions. Then study explicit suspension where semantically equivalent, and native threshold sensitivity where supported. A template snapshot that creates a fresh VM is not necessarily a snapshot of an existing stateful session.

### Figure brief — F09 (figures/F09_native_policy_observation.svg)

- Type: upper categorical observation matrix with platform rows and three gap columns. Each gap labeled "Running" / "Actor Running" / "Pod Running" / "Ready + VMM alive" as appropriate. Mark "no auto-suspend observed" for all five; keep Fast visibly separate.
- Lower two-panel explanatory schematic: keep-running (continuous active state) versus suspend/restore (active → suspended → active). The latter must use dashed lines and label "conceptual / proposed mechanism experiment, NOT observed in native-idle validation".
- Add a small note "Substrate: explicit SuspendActor policy at tested pin". Do not draw fake resource curves or claim universal defaults.

**Takeaway:** Lifecycle capabilities and native lifecycle policies must be evaluated separately.

**Evidence:** [VM raw sessions][vm-raw]; [Fast validation][fast-analysis]; [historical NP/Substrate comparison][historical]; [measurement contract][measurement].

---

## Slide 10 — Observation 2: Verified Continuation Latency and Transport Overhead

**Purpose:** Show the actual preliminary continuation-latency observations and explain their measurement semantics.

### Actual results — post_idle_checkpoint_verification_latency (seconds)

| Stratum | Platform | Gap 1 (primary) | Gap 2 | Gap 3 | Within-session mean |
| --- | --- | ---: | ---: | ---: | ---: |
| VM | Native Pod | 1.010 | 1.239 | 1.238 | 1.162 |
| VM | Agent Substrate | 2.807 | 3.112 | 3.070 | 2.996 |
| VM | SIGs Agent Sandbox | 0.272 | 0.472 | 0.493 | 0.412 |
| VM | OpenSandbox Batch | 0.667 | 0.964 | 0.970 | 0.867 |
| Bare metal | OpenSandbox Fast | 0.687 | 0.952 | 0.963 | 0.867 |

**Transport component (health_s + proxy_establish_s, seconds; separately emitted events):**

| Platform | Gap 1 | Gap 2 | Gap 3 | Mean |
| --- | ---: | ---: | ---: | ---: |
| Native Pod | 0.508 | 0.507 | 0.508 | 0.508 |
| Agent Substrate | 2.057 | 2.043 | 2.038 | 2.046 |
| SIGs Agent Sandbox | N/A | N/A | N/A | N/A |
| OpenSandbox Batch | 0.233 | 0.227 | 0.232 | 0.231 |
| OpenSandbox Fast (bare metal) | 0.242 | 0.247 | 0.244 | 0.244 |

N/A means the adapter did not emit a separate transport event, not zero communication cost.

**Illustrative decomposition of measured Substrate mean:** 2.996 s total; 2.046 s separately recorded transport component; approximately 0.950 s remaining follow-up overhead (includes verification and other work, not a pure execution or restoration measure).

### Speaker notes

The verified continuation latency is a user-facing, correctness-aware endpoint. The current Substrate communication path contributes a substantial observed share of it. Because the actors stayed running, these values are not snapshot restoration measurements. The three gaps are sequential observations from one session, not independent samples; later checkpoints differ in their active assertions. Keep Gap 1 as the planned primary endpoint. Do not interpret equal rounded Fast/Batch means as equivalent mechanisms or statistically indistinguishable performance.

### Figure brief — F10A (figures/F10A_post_idle_latency.svg)

- Type: two separate horizontal dot-plot or grouped-bar panels. VM: four platform rows in canonical order, three marks per row (Gap 1 solid/dark, Gap 2 and Gap 3 lighter/different shapes); x-axis seconds, start at 0, suggested maximum 3.5 s. Bare metal: separate labeled Fast panel with its three marks and labeled axis.
- Use exact data table above; label Gap 1 as primary, not a third independent repeat. Include direct values or a compact adjacent table. If using the same x-scale, still keep panels visibly separated; no cross-stratum ranking.
- Subtitle: "One idle validation session per platform; three correlated checkpoints." No statistical error bars, significance stars, or confidence intervals.

### Figure brief — F10B (figures/F10B_substrate_transport_decomposition.svg)

- Type: single horizontal stacked bar totaling 2.996 s, blue/slate 2.046 s transport and green/gray 0.950 s remaining follow-up. Label both components and the total.
- Caption: "Descriptive mean of three sequential gaps; transport = health + proxy establishment; residual is not pure verifier or restore time."
- Use the actual component values, not estimated percentages from a diagram.

**Takeaway:** Verified continuation measures both platform-specific communication and correctness-check overhead; no resume latency was measured by these native-idle runs.

**Evidence:** [VM raw sessions][vm-raw] and [Fast raw sessions][fast-raw], events post_idle_checkpoint_verification_latency and post_idle_transport. Values are derived directly from final event streams, not historical pilots.

---

## Slide 11 — Observation 3: Idle Resource Consumption and Reclamation

**Purpose:** Show actual resource measurements, clarify the incompatible scopes, and discuss measured cleanup behavior.

### Actual results — sum over three idle windows

| Stratum | Platform | CPU-seconds | Memory GiB·s | Accounting boundary |
| --- | --- | ---: | ---: | --- |
| VM | Native Pod | 0.087 | 10.99 | Workload Pod cgroup |
| VM | Agent Substrate | 4.768 | 61.46 | Worker-Pod cgroup (not isolated actor) |
| VM | SIGs Agent Sandbox | 0.085 | 11.25 | Sandbox Pod cgroup |
| VM | OpenSandbox Batch | 0.790 | 42.97 | Batch Pod cgroup |
| Bare metal | OpenSandbox Fast | 1.490 | 145.53 | Host Firecracker VMM process |

**Actual per-window chart inputs** (CPU-seconds and memory GiB·s, rounded; the total column above is calculated from unrounded source values):

| Platform | CPU gap 1 | CPU gap 2 | CPU gap 3 | Memory gap 1 | Memory gap 2 | Memory gap 3 | Samples/window |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Native Pod | 0.029146 | 0.027532 | 0.029891 | 3.161858 | 3.915473 | 3.916410 | 48 |
| Agent Substrate | 1.632286 | 1.577857 | 1.558079 | 19.498567 | 20.723674 | 21.233853 | 47 |
| SIGs Agent Sandbox | 0.030717 | 0.027506 | 0.027231 | 3.171576 | 4.039783 | 4.039753 | 48 |
| OpenSandbox Batch | 0.254326 | 0.253088 | 0.282278 | 13.593873 | 14.672752 | 14.699201 | 48 |
| OpenSandbox Fast (bare metal) | 0.520000 | 0.500000 | 0.470000 | 38.111397 | 53.636608 | 53.781672 | 46 |

All fifteen windows report valid integrals and CPU/memory coverage ratios of 1.0 over the sampled span (approximately 243 s). This does not imply the complete platform resource footprint is captured.

### Accounting scopes

| Platform | Source | What is and is not included |
| --- | --- | --- |
| Native Pod / Agent Sandbox | cgroup_v2_ssh | Workload/sandbox Pod cgroup; not all cluster/control-plane costs |
| Substrate | worker_pod_cgroup_v2_ssh | Entire worker Pod including runtime overhead; not isolated actor cost; optional actor-leaf diagnostic is separate |
| Batch | opensandbox_batch_pod_cgroup_v2_ssh | Batch Pod and associated processes within its cgroup; not total OpenSandbox control-plane overhead |
| Fast | opensandbox_fast_firecracker_proc_ssh | Host VMM process CPU and resident-memory accounting; not guest-provisioned 4 GiB, all fastlet services, or complete platform cost |

**Physical reclaim:** All 10 final cells report logical_deleted=true and physically_reclaimed=true. Scope: Pod/cgroup for NP and AS, actor-associated runtime evidence for Substrate, Batch CR/Pod/cgroup for Batch, and Fast CR plus host process/jail absence (shared fastlet cgroup need not disappear).

### Actual cleanup latency — idle-session observation (seconds)

| Stratum | Platform | Cleanup |
| --- | --- | ---: |
| VM | Native Pod | 31.822 |
| VM | Agent Substrate | 0.382 |
| VM | SIGs Agent Sandbox | 31.591 |
| VM | OpenSandbox Batch | 1.274 |
| Bare metal | OpenSandbox Fast | 4.952 |

### Speaker notes

The resource costs demonstrate continued measured consumption during idle. Same units do not guarantee comparable scopes: Worker-Pod consumption cannot be labeled per-actor consumption, and VMM RSS cannot be equated to pod memory.current or guest allocation. No total-platform efficiency ranking is justified. The cleanup values are end-to-end release phase timings with distinct native semantics; NP/AS take roughly 32 s in these runs, but a grace-period/controller/waiting explanation remains a hypothesis until the phases are instrumented. Do not attribute resource differences causally to QoS, an init container, or isolation technology from this single pass.

### Figure brief — F11A (figures/F11A_idle_resource_measurements.svg)

- Type: two metric panels (CPU-seconds; memory GiB·s), each subdivided by accounting scope and stratum. Prefer labeled value cards or small-multiple per-scope bars; keep NP/AS together only where their pod boundaries match, show Substrate and Batch with explicit scope labels, and Fast in a separate bare-metal inset.
- Display the actual totals above; optionally use three segmented per-gap bars using the per-window table. Each unit must have its own axis. If scopes differ, avoid sorting bars by magnitude or providing overall rank labels.
- Show sample count/coverage in a short caption; mark "one idle session per platform; not a common system-cost boundary".
- Do not stack CPU and memory into a single score, draw cross-stratum comparisons as controlled effects, or infer missing platform components.

### Figure brief — F11B (figures/F11B_accounting_boundaries.svg)

- Type: four conceptual cross-sections, each with a clearly outlined measured scope: (1) NP/AS workload/sandbox Pod cgroup; (2) Substrate worker Pod enclosing actor sandbox plus shared worker runtime; (3) Batch Pod including workload and runtime processes; (4) Fast host VMM process with guest memory and separate shared fastlet/control-plane components outside the measurement.
- Use dashed gray for components outside each scope; label "included" and "not captured" rather than claiming precise per-component quantities.
- For Fast, clearly distinguish VMM process RSS from guest-provisioned memory. Do not draw the shared worker/fastlet as deleted when a session is reclaimed.

### Figure brief — F11C (figures/F11C_cleanup_latency.svg), optional appendix/second visual

- Type: VM-only horizontal bars on a zero-based seconds axis, separate Fast inset. Values from the cleanup table. Label "end-to-end release + reclaim verification", one validation session per platform.
- Show a small three-phase conceptual breakdown (delete request → logical deletion → physical reclaim) labeled "proposed additional instrumentation", without fabricated phase durations.
- Footer: "Platform-specific reclamation scopes; causes of latency differences not established."

**Takeaway:** Resource and reclamation observations are meaningful only when their physical scope and operational definitions are explicit.

**Evidence:** [VM raw sessions][vm-raw]; [Fast raw sessions][fast-raw]; [VM analysis][vm-analysis]; [Fast analysis][fast-analysis]; [Substrate accounting analysis][substrate-accounting]. Resource values are sums of idle_end.resource_integrals fields; cleanup values are cleanup_end.duration_s.

---

# PART V — CHALLENGES AND EXPERIMENTAL VALIDITY

## Slide 12 — Challenges, Solutions and Lessons Learned

**Purpose:** Reframe technical blockers as threats to experimental validity and show the concrete corrections.

### On-slide content

| Challenge | Experimental risk | Implemented response |
| --- | --- | --- |
| Canonical artifact inaccessible / Fast nc requirement | Different or unavailable workloads | Public reconstruction, strict Status API, minimal shared compatibility derivative, pinned digest |
| Batch scheduled on control plane in an earlier run | Node/background-load confounding | Pin all final VM workloads to same worker; remove inappropriate toleration; check actual placement |
| Resource requests and limits differed | QoS/capacity differences | Align workload resource targets and Batch main requests/limits; disclose remaining WorkerPool/init-container differences |
| Idle transport/observation could disturb state | Observer-induced wake-up or reconnect | Pause transport; passive control-plane and host observation |
| Substrate WorkerPool schema error | Invalid placement specification and failed acquisition | Correct template.nodeSelector schema; regression test; revalidate affected VM matrix |
| Different final execution revisions | Weak provenance if ignored or rewritten | Git-object stratum-specific equivalence; preserve original gates byte-for-byte |
| Ephemeral experiment nodes | Loss of primary evidence | Durable preservation and unique run directories; fail closed on missing required evidence |

### Two case studies to discuss

**Placement:** Earlier Batch ran on the CP while the other VM workloads ran on the worker. Corrected final validation places all four on one worker. This removes a known confound but does not guarantee identical QoS or total runtime resources.

**Provenance:** Fast passed on 55a10e0, while VM passed on 44228aa after the Substrate-specific schema correction. The equivalence audit verifies Git ancestry and shared/Fast file identity; only the approved Substrate adapter runtime delta plus test/docs changes are allowed. The original gates are retained. The verification-tool revision is not an experimental execution revision.

### Actual cache-related observation

| Fast session (bare metal) | Acquire latency (s) | First-cycle completion (s) |
| --- | ---: | ---: |
| Reference | 32.991 | 2.141 |
| Native idle | 2.165 | 3.248 |

Acquisition precedes the idle intervention. The approximately 15.2× acquisition difference cannot be caused by the future idle gap. Historical Fast runs suggest cache effects, but the cause of the final pair's difference has not been isolated. Snapshot/OCI cache, readiness, scheduling and order must be measured and controlled.

### Speaker notes

Do not walk through every installation error. Select placement, cache, and provenance as examples of scientific consequences of engineering decisions. Different Git SHAs do not automatically invalidate unaffected strata if the permitted equivalence is verified from actual objects and the original evidence is retained. The aggregate gate is a reproducibility/acceptance mechanism, not a fairness or significance test. Mention that other infrastructure fixes and reservation details are relegated to repository records, not the main presentation.

### Figure brief — F12A (figures/F12A_validity_challenges.svg)

- Type: three-column "Challenge → Correction → Validity improved" matrix with three emphasized cases: workload portability, worker placement, and version provenance. Use simple diagrams rather than screenshots of errors.
- Placement inset: BEFORE (Batch on CP; other VM workload on worker) vs AFTER (all alternatives on same worker); label historical vs final.
- Provenance inset: Fast gate + VM gate → programmatic shared-code equivalence → aggregate PASS; only approved Substrate change. Do not imply identical full Git SHA.

### Figure brief — F12B (figures/F12B_fast_acquire_variability.svg)

- Type: two side-by-side value cards or zero-based bars, 32.991 s and 2.165 s, labeled reference and idle-session acquisition, both bare-metal Fast.
- Annotation "Acquire occurs before idle; cause not isolated." Optional smaller first-cycle values from the table.
- Use "cache/order hypothesis" as a question label, not a proven cold/warm category for this final pair.

**Takeaway:** Engineering failures exposed threats to validity; the fixes improved experimental control and auditability.

**Evidence:** [image verification][image]; [VM analysis][vm-analysis]; [Fast analysis][fast-analysis]; [equivalence audit][equivalence]; [measurement contract][measurement].

---

## Slide 13 — Are Our Experiments Rigorous and Comparable?

**Purpose:** Give a defensible assessment of what is controlled, what is a treatment variable, and what remains confounded.

### On-slide content — alignment matrix

| Dimension | Current status | Interpretation |
| --- | --- | --- |
| Workload image / trace / partition | Aligned | Same frozen input across five platforms |
| Checkpoint criteria and requested idle | Aligned | Same task-state contract and idle protocol |
| Logical metric definitions | Aligned at driver level | Adapter-native readiness/cleanup implementation differs |
| VM placement | Aligned within stratum | Same intended worker; actual placement verified |
| Effective CPU/memory / QoS | Partial | WorkerPool and Batch init differ |
| Cache / execution order | Partial | Warm-image plan; snapshot cache and fixed reference-first order need stronger controls |
| Native lifecycle policy | Intentionally observed | Not forced into identical state; study policy and mechanism separately |
| Resource accounting scope | Not fully aligned | Pod, worker Pod and VMM process differ |
| Hardware/software environment | Not aligned across strata | VM vs bare-metal confounding; different stack/topology |
| Independent repeated sessions | Pending | One final validation session per cell |

### Metric-level comparability

| Metric | Defensible comparison now | Limitation / requirement |
| --- | --- | --- |
| Application correctness / replay progress | Same task assertions across all five | Only observable states covered by this trace |
| Acquire / first-cycle / replay latency | Descriptive within-stratum end-to-end comparison | Cache/readiness/API/limits; no isolated runtime causal claim |
| Verified continuation latency | Descriptive within-stratum endpoint | Transport and verification included; no pure restore interpretation |
| Idle CPU / memory | Report separately by measurement scope | Need matched boundary and host/platform baseline for overall efficiency ranking |
| Logical deletion / physical reclaim | Functional acceptance across platforms | Different physical release scopes; compare phase timings with care |
| Suspend/resume overhead | Not measured by final native-idle matrix | Explicit lifecycle mechanism experiment required |
| Overall five-platform ranking | Not justified | Matched infrastructure, resource semantics and repeated evaluation needed |

**Reference-control issue:** 4 checks in reference vs 7 in idle. Do not interpret T_idle − T_reference − 729 s as pure idle recovery overhead. The extra re-verification and transport operations remain in that difference.

### Speaker notes

The design is rigorous at the workload/acceptance level, and the validation record is auditable. That does not make all resulting numbers interchangeable. The correct claim is functional validity and preliminary within-stratum system-level observations. The same protocol is necessary but not sufficient for causal comparisons of isolation technologies. Keep one session as the independent unit. Report failed attempts as part of reliability; successful-run latency analysis must state its denominator. No formal ranking or significance claims at this stage.

### Figure brief — F13 (figures/F13_comparability_matrix.svg)

- Type: labeled status matrix (Aligned / Partial / Not aligned / Treatment variable / Pending) for dimensions in the table. Use shapes/text plus colors; native policy receives a distinct blue observation label rather than a red error.
- Small side/bottom panel: "Can conclude: functional validity + controlled preliminary observations" vs "Cannot yet conclude: statistically reliable overall ranking / pure mechanism performance".
- If a second table is needed, show metric classes in a small comparison legend; do not compress both dense tables into unreadably small text.
- No green "all metrics comparable" banner or aggregate PASS = fairness arrow.

**Takeaway:** The benchmark is validated, but full cross-platform performance comparability requires additional controls.

**Evidence:** [measurement contract][measurement]; [VM analysis][vm-analysis]; [Fast analysis][fast-analysis]; [Substrate accounting][substrate-accounting]; [aggregate audit][equivalence]; [formal protocol][formal-protocol].

---

# PART VI — OPTIMIZATION AND NEXT STEPS

## Slide 14 — Improving the Experimental Methodology

**Purpose:** Turn each observed limitation into a concrete, separately versioned experimental improvement. All items below are proposals unless explicitly described as existing.

### A. Separate policy evaluation from lifecycle mechanism evaluation

| Experiment family | Intervention | What to measure | Status |
| --- | --- | --- | --- |
| Native idle (A1) | No forced lifecycle action; 243 s inactivity | Observed policy, correctness, continuation and resource cost | Existing frozen validation protocol |
| Explicit lifecycle (A2, proposed extension) | On supported platforms, request actual session suspension and later resume | Suspend latency, resource/snapshot cost while suspended, resume-to-verified-continuation, state fidelity | Substrate-specific explicit_suspend_resume runner exists; separate from final ten-cell matrix |
| Idle-duration sensitivity (A3, proposed) | Audit deployed policy triggers; test selected durations e.g. 60/243/600 s where applicable | Transition probability/state, time to transition, resource and latency trade-off | Not yet executed as a formal matrix |

For A2, compare equivalent semantics only; distinguish session-state save/restore from container restart, fresh template creation, or deletion/recreation. Unsupported mechanisms are N/A, not zero latency. Match **total inactivity budget** if estimating end-to-end policy trade-offs; alternatively explicitly label a fixed suspended dwell and measure transition time separately. Record snapshot/storage footprint, remaining active memory, and re-verification outcome. For A3, select durations using actual policy documentation; longer idle is not expected to trigger an explicitly-only suspension policy.

### B. Introduce a matched zero-gap control

| Protocol | Sequence at each gap boundary |
| --- | --- |
| Current reference | Replay → verify → next replay |
| Proposed matched zero-gap | Replay → verify → same transport pause/reconnect (where applicable) → re-verify → next replay; zero intentional wait |
| Current native idle | Replay → verify → same pause → wait 243 s → reconnect/re-verify → next replay |

The matched control would retain all seven verification invocations and the same logical transport operations while changing only intended wait. Compare the same post-boundary endpoint and resource scope. Actual overhead of pausing/reconnecting is nonzero even with zero intentional wait. This control is not a replacement for the existing reference, and must be validated independently.

### C. Align resource accounting and effective allocation

| Level | Proposed measure |
| --- | --- |
| Sandbox-level | Direct sandbox / closest isolated runtime unit; label coverage and semantics |
| Runtime-level | Worker, fastlet, VMM and relevant runtime services; shared vs dedicated scope |
| System-level | Matched host/cluster measurement of relevant platform resources, including control-plane components |

Measure no-workload platform baseline and workload-present state with matched observation windows. Report absolute cost and incremental cost (with workload minus baseline) with uncertainty; avoid double counting or dividing shared runtime cost by actor count without a justified model. Separate actual usage from reserved resource capacity, snapshot/disk occupancy and capacity released during idle. Record effective requests, limits, QoS and placement.

### D. Reduce infrastructure, cache and order confounding

- Add Native Pod on matched bare metal as a direct baseline for Fast, plus its existing VM counterpart. The new baseline bridges environments but does not prove the same environment effect for every architecture. Ultimately prefer all platforms on matched hardware/software if feasible.
- Record OCI image readiness and Fast snapshot/template/cache state; design separate verified cold/warm acquisition experiments rather than labeling the current pair causally.
- Instrument cleanup stages (request, object gone, physical reclaim) and transport phases without changing native policy.
- Predefine/counterbalance or seeded-randomize mode and platform order before measurements, after team agreement. The current protocol is fixed order, reference then idle; do not describe it as randomized.

### Speaker notes

Do not suggest immediately changing all five validated adapters. Keep the frozen baseline campaign as its own experimental version. Prioritize improvements that answer the identified methodological questions. The matched zero-gap control is critical to separate extra verification from idle-related effects; a matched bare-metal baseline is critical for Fast; resource scope alignment is critical for efficiency claims. Explicit lifecycle experiments answer a separate mechanism question. Confirm the supervisor's priorities before expanding the matrix.

### Figure brief — F14A (figures/F14A_policy_vs_mechanism.svg)

- Type: three-lane diagram: existing native idle (observe), proposed explicit suspend/resume (suspend → suspended dwell → resume → re-verify), proposed duration sensitivity (60 / 243 / 600 s candidate windows with applicability check).
- Clearly mark the latter two as proposed extension/diagnostic; annotate that explicit Substrate support/runner exists, not that it was part of all five final validation cells.
- Do not depict Fast template instantiation as proven stateful restoration.

### Figure brief — F14B (figures/F14B_matched_zero_gap_control.svg)

- Type: three horizontal lanes focused on one gap boundary: Reference, Proposed matched zero-gap control, Native idle. Use matching Replay/Verify and Reconnect/Re-verify boxes; the two latter lanes differ in intentional wait only.
- Label 4 vs 7 total checks and "0 s intended wait ≠ zero control overhead". Dashed proposed lane. No measured latency values.

### Figure brief — F14C (figures/F14C_accounting_and_environment_alignment.svg)

- Type: two-part method diagram. Left: nested sandbox/runtime/system scopes with a separate no-workload baseline → workload-present → incremental resource difference concept. Right: VM and bare-metal panels connected by a highlighted Native Pod baseline, proposed addition in dashed outline, Fast only in bare metal.
- Label "proposed" on new scope measurements and bare-metal NP baseline. No fabricated resource values or claim that baseline subtraction solves all confounding.
- Optional callout for cache-state and cleanup-phase instrumentation.

**Takeaway:** Future controls will isolate idle-policy effects, restoration mechanisms, and resource overhead rather than conflating them.

**Evidence for motivation:** [driver][driver]; [measurement contract][measurement]; [explicit Substrate runner][explicit-runner]; [Substrate accounting][substrate-accounting]; [formal protocol][formal-protocol]. New experiments are recommendations, not completed results.

---

## Slide 15 — Formal Evaluation and Research Roadmap

**Purpose:** Define the next milestone, decision gates and research questions for supervisors.

### On-slide content — current formal evaluation plan (not yet run at this snapshot)

| Stratum | Platforms | Modes | Scheduled attempts per cell | Total |
| --- | ---: | ---: | ---: | ---: |
| VM | 4 | 2 (reference, idle) | 5 | 40 |
| Bare metal | 1 | 2 (reference, idle) | 5 | 10 |
| Total | 5 | 2 | 5 | 50 |

Five scheduled attempts per combination are not guaranteed five successful repetitions. Preserve every attempt and report PASS/FAIL/BLOCKED counts and reasons; do not silently replace failures. Report latency/resources for valid sessions with explicit n and success rate over all attempts. Separately authorize supplementary runs if required.

### Current controls and proposed refinements before data collection

| Control | Current protocol / proposed refinement |
| --- | --- |
| Provenance | Frozen workload, execution SHAs, tool version; verify host preflight and original gates |
| Cache | Pre-pull image; documented warm-up if needed, not counted; no cache flush/reinstall mid-matrix; additionally record snapshot cache readiness |
| Order | Fixed rounds, platform-major with reference then idle; discuss counterbalancing before launch and record any protocol revision |
| Correctness & evidence | Acceptance plus durable preservation; stop on fatal infra/reclaim/preserve errors; keep ordinary failures |
| Analysis | Session-level raw points, median/mean/min/max/sample SD where appropriate; success rate; Gap 1 primary and later within-session gaps separately |
| Comparability | Separate VM/Fast strata and resource boundaries; do not pool validation/smoke or extension results |

### Roadmap

| Priority | Task | Deliverable |
| --- | --- | --- |
| P0 | Complete live preflight and separately authorize frozen 40+10 initial campaign | Independent-session observations with full evidence and variability estimates |
| P1 | Matched zero-gap control; explicit lifecycle mechanism study; idle-threshold audit/sensitivity | Explain actual recovery vs protocol overhead and lifecycle policy effects |
| P1 | Matched bare-metal Native Pod baseline; aligned host/runtime resource accounting; cold/warm acquisition; phased cleanup | Reduce confounding and make resource/latency interpretation stronger |
| P2 | More traces, concurrency and later scenarios | Generalizability and workload diversity |

### Questions for discussion

1. Should native policy behavior and explicit suspend/resume mechanisms be separate evaluation axes? (Recommendation: yes.)
2. Which common accounting boundary is most meaningful for the resource-efficiency research question: per-sandbox, incremental deployment cost, or full platform cost?
3. Should a matched bare-metal baseline be collected before making stronger Fast comparisons?
4. Which targeted controls must precede the formal campaign, and which can be a separately versioned follow-up?

### Speaker notes

At the evidence cutoff the aggregate gate is PASS, but the live execution-host preflight and explicit repeat authorization are still required. No formal results are claimed. Initial n=5 is a feasibility/variability campaign, not an automatic guarantee of adequate statistical power. The outcome of the methodology discussion may change the next protocol; changes must be documented before collecting data, not after inspecting results. Do not present infrastructure reservation details in the main talk.

### Figure brief — F15 (figures/F15_formal_evaluation_roadmap.svg)

- Type: left validation-to-formal-matrix graphic, right prioritized research roadmap.
- Matrix: five platform rows, each with two groups of five empty planned slots labeled Reference and Native idle; VM rows grouped separately from Fast. Clearly label "planned, not completed" and 40 + 10 = 50 scheduled attempts.
- Roadmap: P0 Frozen repetitions → P1 Mechanisms & controls / Comparable accounting & environment → P2 Diversity and concurrency. Keep P1 branches parallel rather than imply unapproved ordering.
- Use outlined planned nodes, not green success markers or specific execution dates.

**Takeaway:** Move from functional validation toward rigorous, interpretable comparative evaluation, with the remaining threats to validity made explicit.

**Evidence:** [formal evaluation protocol][formal-protocol]; [aggregate status][aggregate]; [launch-path audit][launch-audit]; [latest preparation record][prep-status].

---

# Appendix — Evidence and supporting material

## Appendix A — Assertion contract and scope

Show the full trace-specific assertions only if asked. Use [implemented verifier][verifier] as authority for the live behavior. The [historical manifest][manifest] contains earlier draft provenance fields and is not the final image/trace pin. Distinguish positive and negative controls; do not assert that every proposed live negative-control experiment has been run. Explicitly state that filesystem/functional/progress checks do not prove arbitrary process-memory or external-service continuity.

## Appendix B — Complete acquisition, first-cycle and cleanup measurements

**Actual final validation data, seconds.** One observation per platform–mode cell. First-cycle latency is acquire completion to first replay terminal. These values are not formal performance statistics.

| Stratum | Platform | Mode | Acquire | First-cycle completion | Cleanup |
| --- | --- | --- | ---: | ---: | ---: |
| VM | Native Pod | Reference | 2.931 | 0.859 | 31.903 |
| VM | Native Pod | Idle | 2.905 | 0.845 | 31.822 |
| VM | Agent Substrate | Reference | 2.991 | 1.787 | 0.388 |
| VM | Agent Substrate | Idle | 2.814 | 1.740 | 0.382 |
| VM | SIGs Agent Sandbox | Reference | 1.337 | 1.224 | 31.374 |
| VM | SIGs Agent Sandbox | Idle | 1.324 | 1.251 | 31.591 |
| VM | OpenSandbox Batch | Reference | 1.646 | 1.759 | 2.270 |
| VM | OpenSandbox Batch | Idle | 1.848 | 1.760 | 1.274 |
| Bare metal | OpenSandbox Fast | Reference | 32.991 | 2.141 | 4.984 |
| Bare metal | OpenSandbox Fast | Idle | 2.165 | 3.248 | 4.952 |

Optional F-A1 (figures/F_A1_full_latency_matrix.svg): three separate metric panels, each divided into VM and bare-metal panels; reference/idle side-by-side within a platform. No cross-stratum ranking; no error bars. Source: acquire_end, common_first_exec_latency and cleanup_end event durations.

## Appendix C — Validation and reproducibility contract

The final validation bundle contains four replay ranges, four/seven successful checkpoint checks, trace identity verification, required idle resource integrals/coverage and cleanup/reclaim evidence as appropriate to the mode. Original artifacts and acceptance records are preserved; aggregate gate verifies both strata and allowed provenance equivalence.

| Evidence role | Frozen identity |
| --- | --- |
| Reporting snapshot (source for this outline) | 8202711ea6ddd36c3d40c0bd5288dd16eee59e65 |
| VM experimentally validated execution | 44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8 |
| Fast experimentally validated execution | 55a10e0cddec365694a1b29a03ebe07370225184 |
| Aggregate verification-tool revision | af9fdf01db0c09be870463b1cef497df88e5e98d |
| Repeat authorization-tool revision | e22140beaa987659357d366cf52e1dd51df4adfe |
| Final OCI image | ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52 |
| Config SHA-256 | 9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6 |
| Trace SHA-256 | 67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a |
| Original bare-metal gate SHA-256 | d3e8b720f57c514a1e0179dfbee0136db866b2590b71f78f06dc6558335ab629 |
| Original VM gate SHA-256 | d562b37dbcdc7403737e977e9a633b959fadf3c429b8a364eb75681b39663ca7 |
| Aggregate gate SHA-256 (preserved report) | 88b4a02c640dc6e6657363a814c27e8928a7a0d39832e7bbda1062acfab102e7 |

Optional F-A2 (figures/F_A2_stratum_equivalence.svg): two original gates with execution SHA → verified Git-object equivalence (only approved Substrate fix + test/docs changes) + matching workload/acceptance → aggregate PASS → separate live preflight and human repeat authorization (pending). No gate mutation or claim of identical full SHA.

**Important:** Older roadmap and analysis files may describe historical pins, pending steps or an earlier exact-SHA policy. Resolve current claims against the final frozen config, original final gates, aggregate equivalence audit and original event streams, not historical status paragraphs.

## Appendix D — Figure production queue

All listed assets are pending generation. The main deck can use the native slide tables above in place of selected diagrams if space is limited.

| ID | Slide | Asset filename | Content / type | Data source |
| --- | ---: | --- | --- | --- |
| F01 | 1 | F01_progress_summary.svg | Maturity diagram + KPI strip | Slide 1 |
| F02 | 2 | F02_workload_reconstruction.svg | Artifact lineage | Slide 2 |
| F03 | 3 | F03_django_checkpoints.svg | Four actual workspace checkpoints + regex inset | Slide 3 |
| F04 | 4 | F04_unified_framework.svg | Shared driver and five adapters architecture | Slide 4 |
| F05 | 5 | F05_environment_strata.svg | VM and bare-metal setup | Slide 5 |
| F06 | 6 | F06_reference_vs_native_idle.svg | Two protocol lanes | Slide 6 |
| F07A | 7 | F07A_metric_boundaries.svg | Timing brackets | Slide 7 |
| F07B | 7 | F07B_idle_integral_and_reclaim.svg | Conceptual CPU/memory integrals and reclaim | Slide 7 |
| F08 | 8 | F08_validation_matrix.svg | Actual PASS matrix and counts | Slide 8 |
| F09 | 9 | F09_native_policy_observation.svg | Observed states + conceptual policy trade-off | Slide 9 |
| F10A | 10 | F10A_post_idle_latency.svg | Actual three checkpoint latencies per platform, separate strata | Slide 10 numeric table |
| F10B | 10 | F10B_substrate_transport_decomposition.svg | Actual observed transport decomposition | Slide 10 numeric table |
| F11A | 11 | F11A_idle_resource_measurements.svg | Actual idle CPU and memory, explicit boundaries | Slide 11 numeric tables |
| F11B | 11 | F11B_accounting_boundaries.svg | Measured vs unmeasured runtime scopes | Slide 11 |
| F11C | 11 / appendix | F11C_cleanup_latency.svg | Actual release/reclaim observations | Slide 11 numeric table |
| F12A | 12 | F12A_validity_challenges.svg | Threats, fixes, provenance | Slide 12 |
| F12B | 12 | F12B_fast_acquire_variability.svg | Actual two acquisition observations | Slide 12 numeric table |
| F13 | 13 | F13_comparability_matrix.svg | Alignment and claim limits | Slide 13 |
| F14A | 14 | F14A_policy_vs_mechanism.svg | Existing policy protocol + proposed mechanisms | Slide 14 |
| F14B | 14 | F14B_matched_zero_gap_control.svg | Proposed operation-matched control | Slide 14 |
| F14C | 14 | F14C_accounting_and_environment_alignment.svg | Proposed scopes and matched baseline | Slide 14 |
| F15 | 15 | F15_formal_evaluation_roadmap.svg | Planned 50 attempts + research priorities | Slide 15 |
| F-A1 | Appendix B | F_A1_full_latency_matrix.svg | Optional full actual latency panel | Appendix B numeric table |
| F-A2 | Appendix C | F_A2_stratum_equivalence.svg | Optional gate/provenance diagram | Appendix C |

## Closing statement / suggested narration

During the past two weeks, we implemented and validated a correctness-aware, trace-driven benchmark for intermittent agent workloads across five sandbox platforms. All ten reference and native-idle validation cells passed under a shared workload contract. Our observations indicate that native inactivity does not necessarily trigger suspension, communication contributes to verified continuation latency, and heterogeneous runtime accounting scopes limit direct resource comparisons. The next step is a formal repeated evaluation, supplemented by targeted controls for lifecycle mechanisms, idle duration, cache state, effective resource allocation and environmental comparability.

## Source index (immutable reporting evidence)

All repository source links below point to the reporting snapshot, except upstream references and the previous presentation. Primary measured values above were checked against all ten final events.jsonl files; older pilot runs are not pooled. Use the final event directories, not duplicated mirrors, as the data source for subsequent figure generation.

[snapshot]: https://github.com/Paperpaperdog/Agent_Sandbox/commit/8202711ea6ddd36c3d40c0bd5288dd16eee59e65
[week5]: https://docs.google.com/presentation/d/1K1351WhcbIeB3r2O3uwuAcTyZQQOKVIy/edit
[sweperf]: https://github.com/gke-labs/sweperf/tree/c30c0d6d347d5715a48c543992f90363659fc6ef
[evocode]: https://github.com/UniPat-AI/EvoCodeBench/blob/f8fcfaa1c9ad1c5b0bbc433323b587e4ddea2f32/README.md
[idle-paper]: https://arxiv.org/html/2608.00101v1#S9.T8
[plan]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_implementation_plan.md
[readme]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/README.md
[steps]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/workloads/sweperf/step_inventory.md
[image]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_final_campaign_image_verification_2026-12-14.md
[config]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml
[manifest]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/verifiers/assertion_manifest.yaml
[verifier]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/verifiers/django_11099.py
[driver]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/scenarios/scenario_a.py
[adapters]: https://github.com/Paperpaperdog/Agent_Sandbox/tree/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/adapters
[acceptance]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/validation/acceptance.py
[measurement]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_measurement_contract.md
[historical]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_historical_four_cell_analysis_2026-12-14.md
[vm-analysis]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md
[fast-analysis]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md
[substrate-accounting]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/scenario_a_substrate_accounting_2026-12-11.md
[vm-raw]: https://github.com/Paperpaperdog/Agent_Sandbox/tree/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results
[fast-raw]: https://github.com/Paperpaperdog/Agent_Sandbox/tree/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z
[vm-gate]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
[fast-gate]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json
[aggregate]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
[equivalence]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/stratum_code_equivalence_audit.md
[offline-tests]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/launch_path_audit/offline_unittest_suite.log
[launch-audit]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/launch_path_audit/launch_path_audit.json
[explicit-runner]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/benchmark/scripts/run_explicit_suspend_resume.sh
[formal-protocol]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/formal_vm_prep_20261215T092022Z/FORMAL_VM_40_SESSION_PROTOCOL.md
[prep-status]: https://github.com/Paperpaperdog/Agent_Sandbox/blob/8202711ea6ddd36c3d40c0bd5288dd16eee59e65/research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/formal_vm_prep_20261215T092022Z/reschedule_20261215/RESCHEDULE_REPORT.md
