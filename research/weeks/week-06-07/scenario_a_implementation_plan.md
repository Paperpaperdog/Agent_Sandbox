# Scenario A — Implementation and Validation Plan (Weeks 6–7)

**Prepared:** 6 December 2026  
**Proposed working period:** 7–20 December 2026 (working days: 7–11 and 14–18 December)  
**Project:** Agent Sandbox Lifecycle Churn, Télécom Paris  
**Status:** implementation roadmap, not an experiment report. All new tasks below are pending until supported by recorded evidence. Dates, priorities, Python, directory layout and team assignments are proposed engineering choices.

## 1. Context and objective

The Week 5 presentation (1 December 2026), particularly slides 7–9, selects one unified workload, proposes a shared driver with five platform adapters, and sets a two-week reproduce-and-integrate milestone. The next step is a minimal, reproducible Scenario A implementation, rather than a broader benchmark survey or deployment of all five architectures.

The [canonical Week 5 protocol at commit 9834f87](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md) governs this work. It supersedes the older synthetic two-turn patch workload, two-chunk/120 s design and the earlier proposal to run two complementary workloads. Scenario B and optional Scenario C are unchanged. The research question is how native sandbox lifecycle handling affects correct continuation latency, idle resource cost and state continuity under intermittent agent execution, not LLM quality.

| Source | Reuse / contribution |
| --- | --- |
| SWE-perf | Existing pre-baked OCI image, recorded terminal-command trace and segmented asynchronous HTTP replay API; no live LLM. |
| Agent Substrate | Existing SWE-perf lifecycle benchmark, task catalog, resource template and default four-cycle chunking. Reproduce its explicit suspend/resume separately. |
| EvoCode-Bench | Cumulative verification semantics: new and still-active prior requirements. Reuse the pattern, not its workload or original task scripts. |
| Our project | Trace-specific verifier, non-interacting idle windows, post-idle re-verification, shared driver, platform adapters, native lifecycle observation, common metrics and comparison protocol. |

### Current implementation status (repository inspection, 6 December 2026)

- Main implementation repository: the latest commit found before this document is [196e474](https://github.com/Paperpaperdog/Agent_Sandbox/commit/196e4749d31ccbbfd5507ec16a2500ed36a872d4), dated 23 November. The Week 4 research snapshot is preserved as historical context.
- Existing [Kubernetes bootstrap](../../../deploy-k8s-g5k) and [Agent Substrate deployment](../../../deploy-grid5000) scripts, Counter Actor acceptance code, provenance capture and offline CI are reusable. The revised deployment still needs current Grid'5000 runtime validation. Counter Actor continuity alone does not establish SWE-perf continuity or arbitrary memory fidelity.
- The separate proposal repository has the selected protocol as of 1 December ([9834f87](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/commit/9834f87968d91d59be24b0ad87e5f813f32255c5)). No verified Scenario A driver, cumulative verifier, cross-platform pilot or comparative performance results were found in the implementation repository.
- Immediate blockers to resolve: pinned image access/contents/provenance, actual trace and checkpoint semantics, live Grid'5000 reservation, installed platform APIs and native policy, resource accounting and adapter feasibility.

### Critical path

```mermaid
flowchart TD
  A[Selected Scenario A design] --> B[Verify pinned artifact and environment]
  B --> C[Reproduce upstream Substrate benchmark]
  B --> D[Continuous four-cycle reference]
  E[EvoCode Oracle example or source review] --> F[Define and validate cumulative checks]
  D --> F
  C --> G[Implement common driver and initial adapters]
  F --> G
  G --> H[Native Pod and Substrate zero-gap checks]
  H --> I[Matched 243 s pilot at concurrency one]
  I --> J[Review correctness, policy, measurements and blockers]
  J --> K[Later platform integration and capacity-gated scaling]
```

First deliver a working reference and two-platform pilot or reproducible blockers. Do not equate an installer, an accepted replay job, or Pod readiness with a verified application result.

## 2. Frozen experiment design (subject to artifact and feasibility validation)

| Parameter | Selected configuration / rationale |
| --- | --- |
| Workload | SWE-perf `django-11099` (15 recorded steps in upstream catalog; Django is a documented example, not the upstream default task). |
| Image | Digest-pinned pre-baked image listed below, same artifact on every platform; availability, architecture and provenance still to be verified. |
| Replay API | `POST /execute` with one-based inclusive `start_step`, `end_step`; poll `GET /status?job_id=...` until terminal status. Verify actual schema against pinned replay source and image. |
| Cycles | Four, matching Substrate default `generateDynamicChunks(15,4)`: 1–4, 5–8, 9–12, 13–15. These are command chunks, not reconstructed semantic user turns. |
| Resources | 2 vCPU and 4 GiB memory **limits** from upstream Django ActorTemplate; record actual requests, limits, storage and runtime controls on each platform. |
| Internal replay sleep | `SWEPERF_DISABLE_INTERNAL_SLEEP=1`, as in upstream template. |
| Main external idle | 243 s after each of first three successful cumulative checks; 729 s (12 min 9 s) scheduled idle per session, excluding all execution/checking/cleanup. |
| Idle rationale | Liu et al., arXiv:2608.00101v1, Sec. 9.1/Table 8: estimated cross-turn container-idle P50 from inter-tool gaps. Not a measured eviction timeout, user think-time median or assertion that platforms suspend after 243 s. |
| Verification | Four cumulative, trace-specific checkpoint contracts; re-run the same contract immediately after each idle gap before new commands. |
| Lifecycle | One logical sandbox per trial; no forced suspend/resume, keep-alives, hidden replay-state resets or recovery by re-running old commands. Observe actual native policy. |
| LLM | No live inference. Fixed commands are reproducible inputs, not a guarantee of deterministic command effects. Do not attribute this digest to Gemini or another generator without provenance. |
| Pilot concurrency | One fresh session per trial. Planned 10-session cell and larger 50/200-session cells are conditional on correctness and measured capacity. |

### Single workflow

| Cycle | Inclusive range | After execution | External idle | Before next replay |
| --- | --- | --- | --- | --- |
| C1 | 1–4 | V1 | 243 s | Re-check V1 |
| C2 | 5–8 | V1–2 | 243 s | Re-check V1–2 |
| C3 | 9–12 | V1–3 | 243 s | Re-check V1–3 |
| C4 | 13–15 | V1–4 | None | Release |

Acquire once, execute the four cycles on the same logical identity, release after final verification, and record cleanup even on failure. Cumulative sets include prior assertions only while still applicable; legitimate state changes update the contract instead of enforcing obsolete assertions. Re-verification is the first interaction after an idle gap and may itself wake or rebind the sandbox.

## 3. Week 6 — Reproduce upstream and establish the reference

### T1. Verify and inspect the SWE-perf artifact (P0)

**Goal:** establish the exact runnable artifact and inspect all 15 commands before writing assertions.

Run on an authorized Docker-capable development environment or test node. The image reference is from the pinned upstream catalog, not proof it is publicly reachable. Verify architecture and available disk/network first; use an isolated test environment rather than executing an unreviewed trace on the host.

```bash
IMAGE='us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea'
docker pull "$IMAGE"
docker image inspect "$IMAGE"
```

Extract the actual trace without starting the container (the expected path must be confirmed against the image):

```bash
CID=$(docker create "$IMAGE")
docker cp "$CID:/trace.json" ./trace.json
docker rm "$CID"
```

If pull, create or copy fails, retain stderr and inspect image configuration or pinned source rather than substituting a mutable tag or guessing the trace. Ensure temporary containers are cleaned up on error. Test image access through the Grid'5000 worker runtime as well; developer-machine pull success is not sufficient. Record image digest, platform/architecture, entrypoint, replay-server version, trace checksum, source revisions, registry/cache and actual generator provenance where available. Do not commit credentials, private content or redistributed artifacts until access/licensing is reviewed.

Analyze each step: exact command/order, working directory, inputs, affected files or state, dependencies, expected effect and exit status, network requirements, nondeterminism, execution side effects, and checkpoint membership. Inspect how replay progress is tracked, how segmented API requests and failure status work, and what is in memory versus on disk. Confirm actual artifact compatibility with Native Pod and Substrate.

Suggested trace inventory: `step | cycle | command/reference | inputs | state changes | expected outcome | dependency/egress | candidate assertion | evidence/notes`. Keep original trace immutable; avoid inventing commands.

**Deliverables:** image inspection/provenance record, trace file or checksum/access instructions, 15-step analysis, pull/run feasibility logs. **Gate:** exact digest and contents verified; 15 contiguous steps identified, or an actionable artifact-access blocker documented.

### T2. Reproduce original Agent Substrate SWE-perf benchmark (P0)

Reuse the existing [deployment runbook](../../../deploy-grid5000/README.md) and [tutorial](../../../deploy-grid5000/TUTORIAL.md). Check Grid'5000 reservation and topology, Kubernetes readiness, worker registry access, resource capacity, installed Substrate revision/binaries and Counter Actor acceptance; rerun the revised deployment validation as needed. Record actual source/binary versions and configuration. Use the [pinned upstream benchmark guide](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/docs/guides/benchmarking.md#sweperf-benchmark) and verify supported CLI flags in the installed build rather than guessing commands.

Configure the Django catalog task and four cycles, not the default task. Run one fresh Actor at a time: Create → replay C1 → Suspend/Resume → replay C2 → Suspend/Resume → replay C3 → Suspend/Resume → replay C4 → Delete. Confirm request acceptance, terminal status of all four chunks, lifecycle events, and cleanup. Capture upstream logs and available lifecycle RPC durations, ResumeToFirstExec, CycleCEL and TaskCEL (ms); inspect their exact boundaries before comparing them to our measurements.

This reproduction is an explicit lifecycle **mechanism test**. It is not a native-idle Scenario A measurement and must not be included as a comparable data row. Upstream replay completion does not independently prove application correctness.

**Deliverables:** exact commands/configuration, deployment/provenance evidence, raw logs, four-cycle result and cleanup record. **Gate:** one complete upstream reproduction on Grid'5000, or documented failure stage and actionable blocker (not a success claim).

### T3. Reproduce one EvoCode-Bench Oracle task (P1; non-blocking)

Choose one complete multi-round task from the pinned [EvoCode-Bench](https://github.com/UniPat-AI/EvoCodeBench/blob/f8fcfaa1c9ad1c5b0bbc433323b587e4ddea2f32/README.md) repository/dataset, record its identity and Harbor version, and follow the documented Oracle quick start. No need to evaluate all 26 tasks or call a live LLM. Expected layout (inspect actual selected task):

```text
task/
├── task.toml
├── environment/Dockerfile
└── steps/
    ├── round-1/
    │   ├── instruction.md
    │   ├── solution/solve.sh
    │   └── tests/test.sh
    └── round-2/ ...
```

Compare each round's reference solution, new checks and still-applicable earlier checks. Record Oracle outputs/rewards and how changed requirements are handled; the expected upstream reward of 1.0 is a target, not a measured result. Fixed reference solutions remove live inference variation, but external effects may still vary.

**Deliverable:** one complete example run and verification-pattern notes, or a pinned-source walkthrough and an explicit reproduction blocker if installation consumes excessive time. The Oracle example is a design reference, not a second Scenario A workload or prerequisite for progressing the SWE-perf reference.

### T4. Establish the continuous reference and cumulative assertion contract (P0)

**Goal:** derive expected state from actual commands and a known-good reference, not from assumptions or job completion alone.

Run the exact image with the same four ranges and internal sleep disabled in an environment known to support continuous execution, initially a local container or Native Pod. Use no additional idle interval or forced suspension. After each range, inspect and capture expected state. Use fresh independent reference repetitions to distinguish stable outcomes from timestamps, temporary files, randomized values and externally dependent effects. Review command semantics and independent functional checks; observed output is not automatically ground truth.

| Candidate verification dimension | Possible check, only if justified by actual trace |
| --- | --- |
| Workspace files | Existence/content, selected file SHA-256, expected directory or mode |
| Code | Git diff or expected semantic patch; exclude legitimate changing artifacts |
| Dependencies | Relevant package versions, environment and importability |
| Application state | Non-mutating targeted tests, expected data or application behavior |
| Replay progress | Supported non-mutating observation if available; ability to execute the next contiguous range without a hidden reset |
| Continuity | Still-valid prior requirements; expected changes reflected at the correct checkpoint |

These are candidate checks, not assertions about what django-11099 actually does. Define checkpoint contracts `V1`, `V1–2`, `V1–3`, `V1–4` using actual paths, values, methods, tolerances, expected changes and evidence. Distinguish application-state loss, replay-server state loss, command failure and verification infrastructure errors. The pinned replay server retains `last_completed_step` in memory; files surviving a restart does not guarantee continuation. Do not modify the engine to mask progress loss, infer memory fidelity from file checks, or claim a generic sandbox-state oracle.

Make checks non-mutating where possible; document interference (e.g., tests writing caches) and apply identical checks to all platforms. At each checkpoint, test the verifier against known-good state and deliberate wrong/missing state in separate isolated negative-control runs. A check must detect relevant regression rather than merely report job completion. Where no justified assertion exists, state the gap explicitly.

Suggested assertion manifest: `checkpoint | assertion_id | first_applicable_cycle | active_through/expected_changes | method | expected | evidence | failure_class`. Freeze and version it with image/trace hashes. Treat tests that cannot run, timeout or return ambiguous output as non-success, not silent pass.

**Deliverables:** zero-extra-idle reference logs for all four boundaries; verified checkpoint manifest and reference values; draft or executable verifier, positive/negative check evidence. **Gate:** all four expected states independently justified and reproducibly checked, or a clearly documented blocker. If reference itself fails, do not interpret later idle-related failures as platform effects.

## 4. Week 7 — Implement and pilot the shared benchmark

### T5. Implement the Common Benchmark Driver and verifier (P0)

Proposed initial language: Python for orchestration, HTTP client, subprocess/SDK adapters, structured logging and tests. Confirm actual platform interfaces before choosing transport libraries. Keep the driver platform-agnostic, SWE-perf image and replay engine unchanged, and the checkpoint contract identical across platforms.

```mermaid
flowchart TD
  D[Common driver: Scenario A] --> R[SWE-perf replay client]
  D --> V[Trace-specific cumulative verifier]
  D --> M[Event recorder and passive observations]
  R --> A[Platform adapter interface]
  V --> A
  D --> A
  A --> P[Native Pod first pilot]
  A --> S[Agent Substrate first pilot]
  A -. later .-> X[SIGs Agent Sandbox]
  A -. later .-> B[OpenSandbox Batch]
  A -. later .-> F[OpenSandbox plus Fast Sandbox]
```

Suggested logical operations: `acquire(config) -> logical_handle`, `execute/replay_request(handle, range)`, `status(handle, job_id)`, `exec_verifier(handle, checkpoint)`, `release(handle)`. A separate passive observation path records lifecycle/resource data without waking the sandbox. Adapter implementation can translate these into native APIs, but cannot change workloads, automatically restore lost state or send hidden keep-alives.

Illustrative orchestration only (not executable production code):

```python
cycles = [(1, 4), (5, 8), (9, 12), (13, 15)]
handle = None
try:
    handle = adapter.acquire(config)
    for i, (start, end) in enumerate(cycles):
        if i > 0:
            idle_without_workload_interaction(config.idle_seconds)
            verify_or_fail(handle, checkpoint=i)
        job = submit_replay(handle, start, end)
        poll_until_terminal_success(handle, job, deadline=config.replay_deadline)
        verify_or_fail(handle, checkpoint=i + 1)
finally:
    if handle is not None:
        release_and_record(handle)
```

Actual implementation must use monotonic timestamps, explicit operation deadlines, job acceptance and terminal-status validation, well-defined failure stages, cleanup after partial acquisition, safe cancellation, retained raw output and clear separation of logical versus physical release. Preserve primary errors when cleanup also fails. Do not blindly retry non-idempotent replay requests or re-run old commands; if outcome is ambiguous, record it and start a fresh trial for subsequent testing. Release/cleanup must be attempted for all created resources.

During each 243 s gap, start timing only after successful preceding verifier completion; stop all workload requests, status polls and active probes that could wake or keep the sandbox alive. Record actual elapsed time. Out-of-band Kubernetes/control-plane/resource observations are allowed only if they do not interact with the workload or alter native idle policy. Existing readiness/liveness or sidecar behaviors must be recorded and checked for interference. The first request after idle is the same prior checkpoint check; do not perform a warm-up request.

Unit tests: exact inclusive ranges; idle occurs exactly three times in main mode; no idle after C4; order of seven verifier invocations (4 after replay, 3 after idle); no replay following failed verification; no polling in idle; deadline/terminal error handling; release on exception; event durations and raw failure output. Use fake adapters/clock for fast tests, then test on real platforms. Reference mode uses zero extra idle and explicitly records its check schedule; keep the same reference/check semantics when comparing modes.

**Deliverables:** shared driver, replay client, cumulative verifier, config and recorder, mock/unit tests, usage instructions. **Gate:** deterministic orchestration tests pass; no hidden state restoration or forced lifecycle operations in main mode.

### T6. Implement first two adapters (P0)

| Operation | Native Kubernetes Pod | Agent Substrate |
| --- | --- | --- |
| Acquire | Create Pod with pinned image and matched resources; wait for usable replay service | Create Actor from validated template; use installed native control API and logical Actor identity |
| Replay/status | Reach unchanged HTTP API using supported transport | Reach same HTTP API through validated Actor execution/network path; allow native wake/rebind without synthetic suspend |
| Verify | Execute identical non-mutating verifier in workload context | Execute same checks in Actor workload context using supported API |
| Observe | Pod UID/state, native lifecycle configuration, node/container usage and relevant controller events | Actor/worker binding and lifecycle events, actual native policy, runtime and control-plane usage where available |
| Release | Delete logical workload, record eventual resource cleanup | Delete Actor, record logical deletion and physical reclamation separately |

Native Pod gives a simple baseline. Agent Substrate provides a contrasting persistent identity and lifecycle mechanism and benefits from existing deployment work. Neither adapter is assumed implemented or functionally supported until tested. Record actual endpoint, operation semantics, installed versions, authentication, reachability, readiness/wake cost, resource controls and observability. A port-forward, probe, long-lived stream, or sidecar must not hide or interfere with native lifecycle; test and disclose if it does. Unsupported operations/semantics are reported as such, not emulated invisibly.

Later: SIGs Agent Sandbox, OpenSandbox BatchSandbox, OpenSandbox + Fast Sandbox, after the common contract works on the initial two. Do not require all platforms to support the same implementation mechanism; require same workload and verification contract. Fast Sandbox needs virtualization feasibility, and BatchSandbox requires a distinct control-path check.

**Deliverables:** two adapters, platform-specific configuration and runbooks, single-session zero-gap correctness evidence, native policy and resource attribution notes. **Gate:** both can acquire, execute all four ranges, verify correct state and release with one logical identity, or explicit platform-specific blockers.

### T7. Execute matched feasibility pilots (P0)

Initial suggested matrix, not a statistically powered experiment:

| Run mode | Platform | Added idle per gap | Cycles |
| --- | --- | ---: | ---: |
| Reference A | Native Pod | 0 s | 4 |
| Reference B | Agent Substrate | 0 s | 4 |
| Pilot A | Native Pod | 243 s | 4 |
| Pilot B | Agent Substrate | 243 s | 4 |

Upstream forced-suspend reproduction remains separate. Use one fresh logical sandbox for each independent run, concurrency one, same image, trace, resource limits, replay sleep setting, check contract, client placement, hardware and declared cache/warm-pool/network/storage conditions where feasible. Record unavoidable differences, policy defaults/tuning, actual resource allocations and failures. Revalidate zero-gap cases before attributing failures to idle. In main mode run four post-cycle checks and three post-idle checks. Preserve all trials, including failed, timeout and unsupported cases; no fabricated completion time.

Primary comparison is C1→C2 (first follow-up). C2→C3 and C3→C4 are correlated transitions within the same session, not independent samples. Use fresh sessions as independent repetitions; pilot only establishes feasibility. Do not report reliable p95/p99 or a platform ranking from one or a few trials. Before formal experiments, freeze deadlines, repetitions, order/randomization, capacity and aggregation plan. Consider 60/600 s sensitivity and 10/50/200-session sweeps only after correctness, actual native policy and capacity gates. The current small VM PoC does not establish larger-scale capacity.

**Deliverables:** raw event/verification logs, matched pilot configuration, actual lifecycle observations and resource measurements or explicit unsupported metrics, correctness and cleanup report. **Success gate (slide 9):** verified continuation on both pilot platforms, or documented actionable blockers. Do not claim a completed comparative benchmark without evidence.

## 5. Measurement and data contract

| Metric | Unit | Definition / measurement boundary |
| --- | --- | --- |
| Acquire latency | ms | Initial logical acquisition request to usable sandbox handle; distinguish API acceptance, readiness and actual first verified use. |
| First-use latency | ms | Initial acquisition request to first successful application interaction; report first verified checkpoint separately. |
| Replay wall time | ms | Cycle submission to terminal completion; retain acceptance/polling boundaries. |
| Server command execution | ms | Replay engine `execution_duration_ms` if available, separately from client elapsed time. |
| Verification latency | ms | Verifier submission to completion; retain pass/fail and individual assertion results. |
| Actual idle duration | s | End of preceding successful check to first post-idle request; record actual monotonic interval. |
| First post-idle interaction latency | ms | First post-idle verifier submission to successful completion, including native wake/rebind if any. |
| Verified continuation latency | ms | First post-idle request through next replay and successful cumulative verification. Excludes scheduled idle itself. |
| Idle CPU consumption | CPU-seconds | CPU time attributable to the session during actual idle window; report accounting scope and shared overhead. |
| Idle memory usage | MiB; MiB·s or GiB·s | Sampled memory footprint and time integral over idle; report sampling cadence and actual/reserved distinction. |
| State verification | pass/fail, counts | All applicable checkpoint assertions, explicit failures and unsupported checks. |
| Lifecycle events | timestamped records | Actual policy, keep-alive, suspend, resume, reclaim/rebind/recreate events if observable; do not infer transitions merely from gap length. |
| Release latency | ms | Request to logical release; record physical reclamation separately when observable. |

Timing example (not measurements): `C1 verification ends → idle 243 s → post-idle V1 → replay C2 → cumulative V1–2`. First post-idle interaction = only post-idle V1 interval; replay wall time = C2 submission-to-completion; verified continuation = start of post-idle V1 to end of V1–2. Do not conflate upstream ResumeToFirstExec with verified continuation.

Suggested structured records: `run_id`, platform, mode, workload/image/trace/verifier/config version, logical handle, physical UID/binding if observable, cycle, step range, event, monotonic timestamp, UTC timestamp, duration, actual idle, job ID, outcome, failure stage/class, assertion results, policy, resource sample/accounting scope, cleanup result. Use JSONL or equivalent plus a metadata manifest, raw logs and derived summaries. Do not log secrets or raw sensitive payloads. Version the data schema and retain original observations. Separate failed/timeout trials from successful latency summaries; report success rates and counts with denominators. Missing resource or lifecycle evidence is `unavailable`, not zero.

## 6. Proposed repository layout (not existing implementation)

Keep existing bootstrap and deployment scripts intact. Add a dedicated benchmark module with reusable orchestration, adapters, verifier and metrics. The tree below is a target structure, not a claim that code/files exist.

```text
Agent_Sandbox/
├── deploy-k8s-g5k/                 # existing
├── deploy-grid5000/                # existing
├── research/                       # existing
│   └── weeks/week-06-07/...
├── benchmark/                      # proposed
│   ├── README.md
│   ├── requirements.txt
│   ├── configs/scenario_a.yaml
│   ├── workloads/sweperf/
│   │   ├── trace.json              # only if redistribution permitted
│   │   ├── provenance.json
│   │   └── client.py
│   ├── verifiers/django_11099.py
│   ├── adapters/
│   │   ├── base.py
│   │   ├── native_pod.py
│   │   └── substrate.py
│   ├── scenarios/scenario_a.py
│   ├── metrics/recorder.py
│   ├── tests/
│   └── run.py
└── results/                        # proposed; store large/sensitive raw logs externally
    ├── reference/
    └── pilot/
```

Keep parameters in a versioned config (image digest, exact ranges, idle seconds, sleep flag, effective limits, timeouts, verifier version). Keep deployment configuration and credentials outside benchmark source. Prefer immutable run directories, machine-readable metadata, and small sanitized summaries/checksums in Git; record location/access instructions for external raw artifacts. Avoid committing secrets, licensed images, excessive raw logs or changing historical research snapshots.

## 7. Two-week schedule and dependencies

Dates are a proposed planning aid, not promised completion dates. Advance only when the preceding evidence gate passes; report blockers at the next meeting.

| Working dates | Task | Dependency | Output |
| --- | --- | --- | --- |
| Dec 7–8 | T1 pinned image/trace | Docker and registry access | Image metadata, trace inventory, access evidence |
| Dec 7–10 | T2 Grid'5000 deployment checks and upstream benchmark | Live reservation, usable Substrate; T1 for replay | Original run logs or blocker |
| Dec 8–10 | T3 EvoCode Oracle | Harbor/task access; non-blocking | One example or source-level verification notes |
| Dec 9–11 | T4 continuous reference and assertions | Verified artifact, actual trace | Four checkpoints and validated contract |
| Dec 14–16 | T5 driver/verifier/recorder | T4 contract; mock interface work can start earlier | Code and unit-test evidence |
| Dec 14–16 | T6 Native Pod adapter | Kubernetes access, interface contract | Zero-gap baseline |
| Dec 15–17 | T6 Substrate adapter | Substrate readiness and replay/exec path | Zero-gap baseline or blocker |
| Dec 17–18 | T7 matched pilot and preliminary analysis | Both adapters and reference checks | Native-policy runs, logs, correctness/limitations report |

### Proposed task ownership (confirm with both researchers)

| Phase | Bingrui — infrastructure | Natalia — workload/correctness |
| --- | --- | --- |
| Week 6 | Grid'5000 readiness, Substrate and official SWE-perf reproduction, artifact access | Trace analysis, one EvoCode Oracle example, reference and assertion design |
| Week 7 | Native Pod/Substrate adapters, lifecycle and resource observation | Common driver, cumulative verifier, structured logs and initial analysis |
| Shared | Agree API and evidence schema, review check contract and run matched pilots | Agree API and evidence schema, review check contract and run matched pilots |

Parallelize independent work but do not split the main experiment into two separate workloads. Swap assignments as needed based on availability; these are recommendations, not agreed responsibilities.

### Execution checklist

- [ ] T1 — Confirm digest-pinned image can be pulled and run, including worker access.
- [ ] T1 — Inspect actual 15 steps, replay semantics and provenance.
- [ ] T2 — Revalidate Grid'5000, Kubernetes and Substrate deployment/Counter acceptance.
- [ ] T2 — Reproduce upstream Django four-cycle benchmark or document blocker.
- [ ] T3 — Reproduce one EvoCode Oracle task or record a source-level walkthrough/blocker.
- [ ] T4 — Complete continuous four-cycle reference.
- [ ] T4 — Freeze and validate cumulative assertions including negative controls.
- [ ] T5 — Implement common driver, verifier and structured recorder; run tests.
- [ ] T6 — Validate Native Pod adapter and zero-gap reference.
- [ ] T6 — Validate Substrate adapter and zero-gap reference.
- [ ] T7 — Run matched one-session pilots (243 s) and retain all failures.
- [ ] T7 — Organize evidence, blockers and next presentation.

## 8. Next supervisor meeting: evidence, not further survey

| Presentation item | Evidence to bring |
| --- | --- |
| Artifact validation | Actual image digest/metadata, trace inventory, access and provenance |
| Upstream reproduction | Command/configuration, original four-cycle logs, explicit suspend/resume observations or blockers |
| Reference execution | Four continuous checkpoints, independent run consistency, failure observations |
| Correctness contract | Concrete trace-derived assertions and positive/negative validation |
| Implementation | Driver, verifier, adapter interfaces, tests and reproducible commands |
| Preliminary pilot | Matched config, actual lifecycle and latency/resource data where available, verification and cleanup results, limitations |

If a blocker remains, identify failing layer, attempted command/config, evidence, possible remediation and what it prevents. Do not claim performance data before execution. The strongest next result is one independently verified end-to-end continuation on each initial platform or an exact, reproducible reason why a platform cannot satisfy the contract.

## 9. Sources and synchronization policy

- [Week 5 presentation (slides 7–9 and speaker notes)](https://docs.google.com/presentation/d/1K1351WhcbIeB3r2O3uwuAcTyZQQOKVIy/edit?slide=id.p9#slide=id.p9), read 6 December 2026; modified 1 December 2026.
- [Canonical selected Scenario A protocol](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md); [Week 5 focused presentation outline](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/week5_focused_presentation_outline.md).
- [SWE-perf pinned source](https://github.com/gke-labs/sweperf/tree/c30c0d6d347d5715a48c543992f90363659fc6ef); [replay.py](https://github.com/gke-labs/sweperf/blob/c30c0d6d347d5715a48c543992f90363659fc6ef/generate-images/replay.py).
- [Substrate benchmark guide](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/docs/guides/benchmarking.md#sweperf-benchmark); [catalog](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/sweperf-images.json); [Django template](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/generated/sweperf-django-11099-template.yaml.tmpl); [driver](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/internal/benchmarking/boomer/sweperf/sweperf.go).
- [EvoCode-Bench pinned README](https://github.com/UniPat-AI/EvoCodeBench/blob/f8fcfaa1c9ad1c5b0bbc433323b587e4ddea2f32/README.md); [dataset](https://huggingface.co/datasets/UnipatAI/EvoCodeBench); [Harbor multi-step format](https://harborframework.com/docs/tasks/multi-step).
- [Liu et al., arXiv:2608.00101v1, Sec. 9.1/Table 8](https://arxiv.org/html/2608.00101v1#S9.T8).

The Week 4 snapshot (canonical commit 0669cd4) remains historical and is not automatically synchronized. This document supplements it with the newer selected Scenario A design and implementation plan; it does not replace the academic master or modify Scenario B/C. Keep protocol changes canonical in Agent_Sandbox_Proposal, pin the source revision, and mirror deliberately. No image download, Grid'5000 execution, verifier implementation, or measured experiment is asserted by adding this plan.
