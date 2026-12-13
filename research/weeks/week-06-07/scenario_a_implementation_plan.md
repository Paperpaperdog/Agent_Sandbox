# Scenario A — Implementation and Validation Plan (Weeks 6–7)

**Prepared:** 6 December 2026  
**Updated:** 9 December 2026, with the Agent Sandbox adapter and GHCR status-API image integration
**Proposed working period:** 7–20 December 2026 (working days: 7–11 and 14–18 December)  
**Project:** Agent Sandbox Lifecycle Churn, Télécom Paris  
**Status:** implementation roadmap, not an experiment report. Completion is indicated in the checklist; the original dates, priorities, directory layout and team assignments are planning context, not commitments.

> **Current-status addendum (9 December 2026):** The common driver, cumulative
> verifier, event/resource recorder, and adapters for Native Pod, Substrate,
> and SIGs Agent Sandbox are implemented. The status-API derivative
> `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`
> has trace SHA-256
> `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` and
> passed a local one-step smoke test. The complete cluster campaign with this
> image is **not yet run**; Agent Sandbox's shared-driver pilot is also pending.
> Native Pod/Substrate historical pilots used the different `261fcc3…` image.
> The canonical Artifact Registry image remains inaccessible. See the current
> [benchmark README](../../../benchmark/README.md) and
> [pinned config](../../../benchmark/configs/scenario_a_ghcr_status_api.yaml)
> before following the older dated checklist below.
>
> **Current-status addendum (13 December 2026):** Native Pod and Substrate
> reference/idle cells have live PASS evidence on OAR `4381822` using the
> pinned GHCR status-API derivative. The shared framework now also contains
> Agent Sandbox, OpenSandbox Batch, and OpenSandbox Fast adapters. Agent
> Sandbox and both OpenSandbox adapters still require live validation; the
> full ten-cell gate is open. OpenSandbox Fast requires a prebuilt template
> and a separate bare-metal KVM/Firecracker/XFS environment stratum.

## 1. Context and objective

The Week 5 presentation (1 December 2026), particularly slides 7–9, selects one unified workload, proposes a shared driver with five platform adapters, and sets a two-week reproduce-and-integrate milestone. The next step is a minimal, reproducible Scenario A implementation, rather than a broader benchmark survey or deployment of all five architectures.

The [canonical Week 5 protocol at commit 9834f87](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md) governs this work. It supersedes the older synthetic two-turn patch workload, two-chunk/120 s design and the earlier proposal to run two complementary workloads. Scenario B and optional Scenario C are unchanged. The research question is how native sandbox lifecycle handling affects correct continuation latency, idle resource cost and state continuity under intermittent agent execution, not LLM quality.

| Source | Reuse / contribution |
| --- | --- |
| SWE-perf | Existing pre-baked OCI image, recorded terminal-command trace and segmented asynchronous HTTP replay API; no live LLM. |
| Agent Substrate | Existing SWE-perf lifecycle benchmark, task catalog, resource template and default four-cycle chunking. Reproduce its explicit suspend/resume separately. |
| EvoCode-Bench | Cumulative verification semantics: new and still-active prior requirements. Reuse the pattern, not its workload or original task scripts. |
| Our project | Trace-specific verifier, non-interacting idle windows, post-idle re-verification, shared driver, platform adapters, native lifecycle observation, common metrics and comparison protocol. |

### Baseline implementation status (repository inspection, 6 December 2026; superseded where noted below)

- Main implementation repository: the initial roadmap was written against [196e474](https://github.com/Paperpaperdog/Agent_Sandbox/commit/196e4749d31ccbbfd5507ec16a2500ed36a872d4), dated 23 November, and then the deployment directory was reorganized in [c22c17f](https://github.com/Paperpaperdog/Agent_Sandbox/commit/c22c17ff1ef679bf6137fb3cab6b92d414896a14) on 6 December 2026 at 15:56 UTC (16:56 CET). This update records the latter repository state. The Week 4 research snapshot is preserved as historical context.
- Existing [EnOSlib Kubernetes bootstrap](../../../deploy/cluster-enoslib) and [Agent Substrate deployment](../../../deploy/substrate) scripts, Counter Actor acceptance code, provenance capture and offline CI are reusable. The new [bare-metal bootstrap](../../../deploy/cluster-baremetal) and independent [Agent Sandbox](../../../deploy/agent-sandbox) / [OpenSandbox](../../../deploy/opensandbox) paths also exist. The revised deployment still needs current Grid'5000 runtime validation. Counter Actor continuity alone does not establish SWE-perf continuity or arbitrary memory fidelity.
- At the 6 December baseline, no verified Scenario A driver, cumulative verifier, cross-platform pilot or comparative performance results were found. The driver/verifier/adapters and later pilot evidence have since been added; see the current-status addendum and checklist.
- Immediate blockers to resolve: pinned image access/contents/provenance, actual trace and checkpoint semantics, live Grid'5000 reservation, installed platform APIs and native policy, resource accounting and adapter feasibility.

### Post-reorganization update: what actually changed

The implementation repository now uses `deploy/` as a single installation entry point, with platform-specific subdirectories. See [the commit comparison](https://github.com/Paperpaperdog/Agent_Sandbox/compare/62113abd33f41bf4aad9f059500689149bf7da58...c22c17ff1ef679bf6137fb3cab6b92d414896a14) and [master deployment tutorial](../../../deploy/TUTORIAL.md).

| Component | Change in `c22c17f` | Implication for the next milestone |
| --- | --- | --- |
| `deploy/cluster-enoslib/` | Existing VM cluster scripts moved from `deploy-k8s-g5k/`; configuration retained. | Reuse for the first two functional pilots; no new cluster installer needed. |
| `deploy/cluster-baremetal/` | Added OAR/kadeploy reservation, node bootstrap and kubeadm cluster initialization. | Provides a path for KVM/Firecracker and future matched bare-metal experiments. |
| `deploy/agent-sandbox/` | Independent SIGs Agent Sandbox installer, example CR and tutorial. | Used for a live one-step replay smoke; common-driver adapter has now been added, with full integration pilot pending. |
| `deploy/opensandbox/` | Batch installer plus Fast Sandbox installation, artifact store, SandboxPool, smoke tests and tutorial. | Existing functional evidence lowers feasibility risk for later integration; same Django workload still needs validation. |
| `deploy/substrate/` | Existing six deployment phases, configuration, helper scripts, manifests and tests moved from `deploy-grid5000/`. | Reuse and revalidate the existing workflow; pin the actual upstream source revision. |
| Shared deployment tooling | `deploy/config.env.example`, `deploy/lib.sh`, `deploy/README.md` and `deploy/TUTORIAL.md`. | Use the new layout for commands, documentation and results provenance. |
| GitHub Actions | Substrate workflow paths changed to `deploy/substrate/**`. | The push run for `c22c17f` completed successfully (Bash syntax, Python unit tests, ShellCheck). This is not a full deployment/runtime test and does not cover every newly added bare-metal/OpenSandbox script. |

#### Newly archived historical OpenSandbox PoC evidence

The [23 November 2026 PoC record](../week-03/poc-run-2026-11-23-opensandbox-fast.md) was added in the 6 December commit. It describes a prior two-node bare-metal run on Grid'5000 Rennes (`paradoxe`), not a new experiment conducted on 6 December. According to the record:

- The bare-metal cluster used Debian 13, Kubernetes v1.31.13, containerd 1.7.24 and Cilium 1.16.6. Both nodes had `/dev/kvm`, `/dev/net/tun`, cgroup v2, XFS reflink and `FirecrackerReady=True` (9/9 checks).
- OpenSandbox Batch created a `python:3.12-slim` sandbox, executed `echo hello-g5k` and `print(6*7)` (output `42`), and destroyed the sandbox; the BatchSandbox object was observed and cleaned up.
- Fast Sandbox host/runtime readiness, RustFS S3-compatible artifact storage, a Firecracker SandboxPool (2/2 fastlets Ready) and a golden SandboxTemplate build succeeded. The SDK created a microVM from the template, executed commands (including `hello-firecracker`), identified the guest OS/kernel and destroyed the sandbox; cleanup was observed.
- The PoC records operational fixes for namespace alignment, egress action handlers, runtime-injected volumes, registry secrets and artifact-store credentials. These are historical troubleshooting evidence, not proof the newly organized automation reruns without intervention.

This is useful Tier-0 create/exec/destroy and prerequisite evidence, not a measured Scenario A result, not a verification of the digest-pinned Django image, and not a new validation of the reorganized scripts. Do not equate the historical Fast Sandbox microVM startup observation with a comparable verified continuation latency.

#### Current status across the five architectures

| Architecture | Deployment / functional evidence | Scenario A status |
| --- | --- | --- |
| Native Kubernetes Pod | Cluster bootstrap available; baseline requires no separate installer. | Four-cycle regen-image reference and idle pilots recorded; see [`scenario_a_preliminary_analysis.md`](scenario_a_preliminary_analysis.md). |
| SIGs Agent Sandbox | Controller installed on Grid'5000; GHCR image pull and one-step replay smoke passed in the user's separate driver. | Common-driver adapter integrated 9 Dec; live validation under this driver's contract pending. |
| Agent Substrate | Source deployment, Counter lifecycle acceptance and offline CI code available; Grid'5000 deployment and workload runs recorded. | Four-cycle regen-image reference and idle pilots recorded; see [`scenario_a_preliminary_analysis.md`](scenario_a_preliminary_analysis.md). |
| OpenSandbox Batch | Historical create/exec/destroy PoC success reported. | Later Django adapter/verification pending. |
| OpenSandbox + Fast Sandbox | Historical KVM, artifact store, pool, template, microVM create/exec/destroy success reported. | Later Django adapter, effective resource controls and native policy validation pending. |

Distinguish three evidence levels: **deployment** (installer / control plane), **functional validation** (create, execute, check and destroy), and **research benchmark** (same workload, verified state, native idle policy, metrics and repeatable cross-platform trials). Deployment and some functional PoCs now have a foundation, but the research benchmark remains to be implemented. The priority is to move from deployment preparation into benchmark execution, not continue general infrastructure refactoring.

### Initial critical path (historical; remaining live gates are listed in the checklist)

```mermaid
flowchart TD
  A[Selected Scenario A design] --> T0[Audit deployment path migration]
  A --> B[Verify pinned artifact and environment]
  T0 --> C[Reproduce upstream Substrate benchmark]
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

## 2. Frozen experiment design (current image pin recorded in the status addendum)

| Parameter | Selected configuration / rationale |
| --- | --- |
| Workload | SWE-perf `django-11099` (15 recorded steps in upstream catalog; Django is a documented example, not the upstream default task). |
| Image | Original protocol target was the canonical digest-pinned pre-baked image; it remains IAM-blocked. The current executable GHCR status-API derivative is pinned in the benchmark config and is the shared image for the new campaign. It is regenerated, not canonical-equivalent. |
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

### T0. Resolve deployment migration follow-ups (P0; time-boxed)

Do a narrow review before relying on the newly organized installation workflow. Do not redesign the deployment architecture again.

| Observed issue / risk | Required action |
| --- | --- |
| Older roadmap links and proposed tree referred to `deploy-k8s-g5k/` and `deploy-grid5000/`. | This document now points at `deploy/cluster-enoslib/` and `deploy/substrate/`; audit remaining live references elsewhere and preserve genuinely historical references with context. |
| [Substrate tutorial](../../../deploy/substrate/TUTORIAL.md) previously described Agent Sandbox/OpenSandbox installers under `../cluster-enoslib` with former `04-install-agent-sandbox.sh` / `05-install-opensandbox.sh` names. | **Fixed in T0:** docs now point at `deploy/agent-sandbox/install.sh` and `deploy/opensandbox/install-batch.sh` / `install-fsb.sh`. |
| [Substrate lib.sh](../../../deploy/substrate/lib.sh) fallback was `DEPLOY_DIR/..`; when synchronized under `<substrate checkout>/deploy/substrate`, this resolved to `<checkout>/deploy`, not the source root. | **Fixed in T0:** `tools/path-safety.sh` resolves two parents when `go.mod` is present, keeps explicit `SUBSTRATE_REPO_ROOT`, and fails closed if ambiguous. Covered by offline unit tests. |
| [sync-to-substrate.sh](../../../deploy/substrate/sync-to-substrate.sh) used `rsync --delete`; an inferred destination based directly on `SUBSTRATE_REPO_ROOT` was unsafe if that variable was the checkout root. | **Fixed in T0:** destination must be `<checkout>/deploy/substrate` (checkout root is rewritten), `--dry-run` supported, unrelated/relative paths rejected. Covered by offline unit tests. |
| [CI](../../../.github/workflows/substrate-deployment-checks.yml) passes for Substrate only. | **Offline T0:** `bash -n` over `deploy/**/*.sh` and Substrate unit tests run locally. ShellCheck was unavailable on the audit host; CI remains Substrate-scoped and should not block T1. |

On a clean checkout, after ensuring no local work would be overwritten, suggested non-mutating checks:

```bash
cd ~/Agent_Sandbox
git status --short
git pull --ff-only origin main
git grep -n -E 'deploy-k8s-g5k|deploy-grid5000|04-install-agent-sandbox\.sh|05-install-opensandbox\.sh' -- '*.md' '*.sh' '*.yml' '*.yaml' || true
find deploy -type f -name '*.sh' -print0 | xargs -0 -n1 bash -n
python3 -m unittest discover -s deploy/substrate/tests -v
```

Review each grep match instead of blindly replacing paths in historical snapshots. Run ShellCheck where available and add narrow regression tests for checkout-root resolution and destination safety. The commands above are a proposed check procedure, not results from this document update.

**Deliverable / gate:** current paths work, the Substrate checkout and sync destination are explicit and validated, relevant offline checks pass, and remaining runtime validation is documented. Start T1 in parallel; do not wait for all platform installation paths.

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

Reuse the existing [deployment runbook](../../../deploy/substrate/README.md) and [tutorial](../../../deploy/substrate/TUTORIAL.md). Check Grid'5000 reservation and topology, Kubernetes readiness, worker registry access, resource capacity, installed Substrate revision/binaries and Counter Actor acceptance; rerun the revised deployment validation as needed. Record actual source/binary versions and configuration. Use the [pinned upstream benchmark guide](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/docs/guides/benchmarking.md#sweperf-benchmark) and verify supported CLI flags in the installed build rather than guessing commands.

#### Testbed choice and concrete bootstrap sequence

| Criterion | EnOSlib VM Kubernetes | Bare-metal Kubernetes |
| --- | --- | --- |
| Native Pod | Supported on a Ready cluster | Supported on a Ready cluster |
| Agent Substrate | Existing documented deployment path | Requires validation on the chosen bare-metal software stack |
| Fast Sandbox | Not the recommended current path | Historical Firecracker/KVM PoC success; current run still needs validation |
| Intended use | Initial single-session Native Pod/Substrate functional pilots | Candidate common hardware environment for later formal comparisons |

**Recommendation:** begin with EnOSlib for the first two platforms, unless a suitable active cluster already exists. Later, prefer the same bare-metal hardware and matched Kubernetes/CNI/runtime/software conditions for formal comparisons across the five architectures, subject to all platforms supporting that configuration. Do not attribute VM-versus-bare-metal differences to sandbox architecture; if matched deployment is infeasible, separate and disclose testbed configurations rather than pooling results. The historical bare-metal PoC used a different Kubernetes version from the current EnOSlib playbook (`v1.36.2`), so version compatibility is an explicit gate.

The current [EnOSlib configuration](../../../deploy/cluster-enoslib/00-config.toml) requests Rennes/paradoxe, one physical server for three hours, one 8-vCPU/16384-MiB control-plane VM and one 8-vCPU/16384-MiB worker VM. The Django template limit is 2 vCPU/4 GiB. This small topology is suitable as a candidate for a one-session feasibility pilot, not evidence that a session fits after runtime overhead or that 10/50/200 sessions are feasible. Check actual node allocatable CPU/RAM, disk, network, registry access, system overhead and reservation walltime before launching runs.

On the authorized Grid'5000 frontend, first inspect existing reservations (`oarstat -u`) and cluster status. If a valid cluster is already available, use it after checking compatibility; do not create a duplicate reservation. If a new EnOSlib reservation is required, review the actual configuration, QCOW2 image path, account/site and walltime, then follow the [cluster tutorial](../../../deploy/cluster-enoslib/DEPLOYMENT.md):

```bash
cd ~/Agent_Sandbox
git status --short
git pull --ff-only origin main
cd deploy/cluster-enoslib
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh
bash 02-prepare.sh
```

On the control-plane node, check `kubectl get nodes -o wide`, `kubectl get pods -A`, Kubernetes/CNI/container-runtime versions and allocatable resources. Establish a simple Native Pod create/exec/verify/delete smoke before the workload. Then follow the [Substrate tutorial](../../../deploy/substrate/TUTORIAL.md): use a clean, authorized, pinned upstream checkout; copy/sync to the exact `<checkout>/deploy/substrate` directory; explicitly configure `SUBSTRATE_REPO_ROOT`, reservation-specific control-plane/worker addresses and registry endpoint, kube context and expected commit. Do not copy illustrative addresses or overwrite existing config. With a reviewed config, run `sudo deploy/substrate/deploy-all.sh` from the upstream checkout. Save `.state/` provenance and `.logs/`, validate the worker runtime can pull the actual pinned Django image, run Counter acceptance, record actual health and clean up retained smoke Actors as appropriate. The optional existing worker-pull test may target a deployed Substrate image, so it is not sufficient evidence for Django access.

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
  A --> X[SIGs Agent Sandbox]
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

### T6. Initial adapter implementation (P0; code now present)

| Operation | Native Kubernetes Pod | Agent Substrate |
| --- | --- | --- |
| Acquire | Create Pod with pinned image and matched resources; wait for usable replay service | Create Actor from validated template; use installed native control API and logical Actor identity |
| Replay/status | Reach unchanged HTTP API using supported transport | Reach same HTTP API through validated Actor execution/network path; allow native wake/rebind without synthetic suspend |
| Verify | Execute identical non-mutating verifier in workload context | Execute same checks in Actor workload context using supported API |
| Observe | Pod UID/state, native lifecycle configuration, node/container usage and relevant controller events | Actor/worker binding and lifecycle events, actual native policy, runtime and control-plane usage where available |
| Release | Delete logical workload, record eventual resource cleanup | Delete Actor, record logical deletion and physical reclamation separately |

Native Pod gives a simple baseline. Agent Substrate provides a contrasting persistent identity and lifecycle mechanism and benefits from existing deployment work. At the time this initial plan was drafted, neither adapter was assumed implemented or functionally supported until tested; both now have historical regen-image runs, and the shared code also includes SIGs Agent Sandbox. The GHCR status-API image still needs live validation across all three. Record actual endpoint, operation semantics, installed versions, authentication, reachability, readiness/wake cost, resource controls and observability. A port-forward, probe, long-lived stream, or sidecar must not hide or interfere with native lifecycle; test and disclose if it does. Unsupported operations/semantics are reported as such, not emulated invisibly.

SIGs Agent Sandbox is implemented against the common contract; its live cross-framework pilot remains pending. The GHCR status-API derivative supports strict exit-code/progress checks for all three implemented adapters. OpenSandbox BatchSandbox and OpenSandbox + Fast Sandbox remain later adapters. Do not require all platforms to support the same implementation mechanism; require the same workload and verification contract. Fast Sandbox needs virtualization feasibility, and BatchSandbox requires a distinct control-path check.

**Initial code deliverable:** Native Pod and Substrate adapters were implemented and exercised on the historical regen image. SIGs Agent Sandbox was later added to the shared contract. The current live-validation gates for all three adapters are listed in the checklist; no claim is made that the GHCR derivative has completed those cluster runs.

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

## 6. Initial proposed repository layout (historical; implementation now exists)

The tree below was the initial target structure, not a description of the current checkout. The `benchmark/` package, shared driver, verifier, recorder, configs and three adapters have since been implemented; see the status addendum and [`benchmark/README.md`](../../../benchmark/README.md). Historical proposal retained for context:

```text
Agent_Sandbox/
├── deploy/                         # existing, reorganized
│   ├── cluster-enoslib/
│   ├── cluster-baremetal/
│   ├── agent-sandbox/
│   ├── opensandbox/
│   ├── substrate/
│   ├── config.env.example
│   ├── lib.sh
│   ├── README.md
│   └── TUTORIAL.md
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

## 7. Initial two-week schedule and dependencies (historical proposal)

The dates below were a planning aid, not promised completion dates, and are now past. Use the current-status addendum and checklist below for remaining work.

| Working dates | Task | Dependency | Output |
| --- | --- | --- | --- |
| Dec 7 (parallel) | T0 migration audit | Current checkout, existing docs | Narrow path/config/sync fixes and offline checks |
| Dec 7–8 | T1 pinned image/trace | Docker and registry access | Image metadata, trace inventory, access evidence |
| Dec 7–10 | T2 Grid'5000 deployment checks and upstream benchmark | Live reservation, usable Substrate; T1 for replay | Original run logs or blocker |
| Dec 8–10 | T3 EvoCode Oracle | Harbor/task access; non-blocking | One example or source-level verification notes |
| Dec 9–11 | T4 continuous reference and assertions | Verified artifact, actual trace | Four checkpoints and validated contract |
| Dec 14–16 | T5 driver/verifier/recorder | T4 contract; mock interface work can start earlier | Code and unit-test evidence |
| Dec 14–16 | T6 Native Pod adapter | Kubernetes access, interface contract | Zero-gap baseline |
| Dec 15–17 | T6 Substrate adapter | Substrate readiness and replay/exec path | Zero-gap baseline or blocker |
| Dec 17–18 | T7 matched pilot and preliminary analysis | Both adapters and reference checks | Native-policy runs, logs, correctness/limitations report |

### Initial proposed task ownership (historical; assignments were not confirmed here)

| Phase | Bingrui — infrastructure | Natalia — workload/correctness |
| --- | --- | --- |
| Week 6 | Grid'5000 readiness, Substrate and official SWE-perf reproduction, artifact access | Trace analysis, one EvoCode Oracle example, reference and assertion design |
| Week 7 | Native Pod/Substrate adapters, lifecycle and resource observation | Common driver, cumulative verifier, structured logs and initial analysis |
| Shared | Agree API and evidence schema, review check contract and run matched pilots | Agree API and evidence schema, review check contract and run matched pilots |

Parallelize independent work but do not split the main experiment into two separate workloads. Swap assignments as needed based on availability; these are recommendations, not agreed responsibilities.

### Initial priorities after the deployment reorganization (historical)

| Priority | Tasks |
| --- | --- |
| P0 — critical path | T0 fix remaining migration path/config issues; T1 pull/inspect Django and analyze 15 steps/API; T2 validate Grid'5000/Substrate and reproduce original SWE-perf; T4 continuous reference and cumulative assertions; T5/T6 shared driver, verifier and first two adapters; T7 matched 243 s pilot. |
| P1 — parallel / secondary | T3 one EvoCode Oracle example; refine resource/lifecycle observation and expand offline CI to newly moved/added scripts. Minimal measurement/event logging remains part of P0. |
| P2 — defer until initial feasibility | OpenSandbox Batch adapter; OpenSandbox + Fast Sandbox adapter; larger concurrency and optional idle sensitivity; Scenario B and optional Scenario C implementation. |

### Execution checklist

- [x] T0 — Resolve live path references, validate Substrate source-root/sync handling and run migrated script offline checks. Evidence: [`t0_migration_audit.md`](t0_migration_audit.md). Runtime redeploy remains open under T2.
- [~] T1 — Digest-pinned image pull still blocked (registry IAM / no Docker on `frennes`). Evidence: [`t1_artifact_access.md`](t1_artifact_access.md). Worker pull still open.
- [x] T1 — 15-step inventory obtained via public SWE-bench traj + `generate.py` (SHA-256 `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68`). Labeled `not_digest_verified` until pinned-image extract compares equal. See `benchmark/workloads/sweperf/step_inventory.md`.
- [x] T2 — Grid'5000 Substrate deploy + Counter verify on OAR `4374535` (CTB/kubelet fixes). Status: [`t2_environment_status.md`](t2_environment_status.md).
- [~] T2 — Upstream django four-cycle on **regen** image (Native Pod + Substrate suspend/resume) recorded; **pinned AR digest still IAM-blocked**. See [`t2_native_pod_four_cycle.md`](t2_native_pod_four_cycle.md), [`t2_substrate_django_four_cycle.md`](t2_substrate_django_four_cycle.md), [`ar_access_request.md`](ar_access_request.md).
- [ ] T3 — Reproduce one EvoCode Oracle task or record a source-level walkthrough/blocker.
- [~] T4 — Assertion contract + functional/pos-neg controls in verifier; live reference on the historical regen image passed via Common Driver. The new GHCR derivative digest and trace hash are frozen in the campaign config; equivalence to the canonical Artifact Registry digest remains unverified. Evidence: [`t4_assertion_contract.md`](t4_assertion_contract.md), [`t5_t6_t7_driver_runs.md`](t5_t6_t7_driver_runs.md).
- [~] T4 — Negative-control *logic* covered in unit tests; live workspace positive/negative exercised on regen reference runs.
- [~] T5 — Common driver with phase timestamps, transport pause, resource samples; Native Pod + Substrate adapters live. Evidence: [`t5_t6_t7_driver_runs.md`](t5_t6_t7_driver_runs.md).
- [x] T6 — Native Pod zero-gap reference on regen (`native_pod_reference_regen2` PASSED).
- [x] T6 — Substrate zero-gap reference on regen (`substrate_reference_regen3` PASSED).
- [x] T7 — Matched 243 s idle pilots on OAR `4374845` (Path C regen, `not_digest_verified`): Native Pod and Substrate both **PASSED** (3×~243 s measured idle + post-idle rechecks). Evidence: [`t5_t6_t7_driver_runs.md`](t5_t6_t7_driver_runs.md), `artifacts/sweperf-regen-20261207/results/`.
- [x] T7 — Idle results copied off CP into `artifacts/sweperf-regen-20261207/results/` before walltime.
- [x] Agent Sandbox adapter added to the shared Scenario A driver; focused offline tests pass.
- [x] GHCR status-API derivative published at `sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`; local one-step smoke passed (`COMPLETED`, exit 0, step 1); trace SHA recorded in the pinned config.
- [x] Native Pod and Substrate live reference/idle cells passed with the pinned GHCR status-API derivative on OAR `4381822`; evidence is preserved under `research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/`.
- [x] OpenSandbox Batch and Fast adapters wired into `benchmark/run.py`, the pinned config, matrix registration, and offline test files.
- [ ] Run Agent Sandbox one `reference` and one `idle` validation session with the same pinned image/config; verify four ranges, cumulative checkpoints, exit code/progress, observations and cleanup.
- [ ] Run OpenSandbox Batch one `reference` and one `idle` validation session; verify SDK transport, exact image/entrypoint, CR/Pod cleanup and resource accounting.
- [ ] Build and verify the exact Fast template, then run one `reference` and one `idle` validation session on bare-metal KVM/Firecracker/XFS.
- [ ] After all ten cells pass, run five independent sessions per platform/mode; preserve every success and failure with unique result directories.
- [ ] Update the canonical research protocol if the campaign formally adopts the regenerated GHCR derivative in place of the inaccessible Artifact Registry image; do not present it as digest-equivalent.
- [ ] Keep Scenarios B/C deferred until Scenario A is validated across all five configurations.

### Initial Cursor task (historical; superseded by completed implementation)

```text
Review the latest Agent_Sandbox repository and prepare the first implementation milestone for Scenario A.

1. Audit the recent deploy/ directory reorganization. Fix obsolete path references in the implementation roadmap and deployment tutorials, verify Substrate repository-root resolution and sync-destination safety, and preserve existing deployment behavior. Run relevant offline checks.
2. Create a minimal benchmark/workloads/sweperf/ structure for artifact acquisition and inspection.
3. Use the exact digest-pinned django-11099 image specified in the canonical Scenario A protocol.
4. Implement a reproducible script to pull and inspect the image, extract the trace, record provenance, and analyze all 15 recorded steps. Keep original input immutable; do not commit credentials or restricted artifacts.
5. Inspect the pinned SWE-perf replay API and document execution, status polling, continuation state and failure semantics.
6. Prepare the continuous four-cycle reference workflow using ranges 1–4, 5–8, 9–12 and 13–15, without extra idle or forced suspension.
7. Save actual execution evidence and clearly report any blockers. In parallel, revalidate the existing Grid'5000/Substrate deployment and reproduce the original upstream benchmark when the environment is available.

Do not invent trace commands or expected assertions. Do not claim successful reproduction without real execution logs. Do not modify the upstream replay engine or implement the remaining platform adapters yet.

Follow research/weeks/week-06-07/scenario_a_implementation_plan.md and the canonical Week 5 Scenario A protocol.
```

## 8. Next supervisor meeting: evidence, not further survey

### First milestone: four concrete outputs

| Required output | Why it matters |
| --- | --- |
| Actual trace.json (or authorized retrieval/checksum) and a 15-step analysis | Establishes artifact access and understanding; prevents invented checks. |
| Original Substrate SWE-perf four-cycle logs (or reproducible blocker) | Establishes upstream explicit-lifecycle reproduction. |
| Continuous reference run logs at all four boundaries | Establishes baseline segmented execution without added idle. |
| Concrete cumulative assertion contract, validation and evidence | Establishes an independent common correctness oracle for the cross-platform experiment. |

This was the initial critical path. The current remaining work is live validation of the GHCR image through all three implemented adapters; see the 9 December addendum and active checklist below.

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

- [Deployment reorganization commit `c22c17f`](https://github.com/Paperpaperdog/Agent_Sandbox/commit/c22c17ff1ef679bf6137fb3cab6b92d414896a14), [current deployment tutorial](../../../deploy/TUTORIAL.md), [Substrate CI definition](../../../.github/workflows/substrate-deployment-checks.yml) and [historical OpenSandbox/Fast Sandbox PoC](../week-03/poc-run-2026-11-23-opensandbox-fast.md). The commit's push CI passed; no new runtime tests were run for this documentation update.
- [Week 5 presentation (slides 7–9 and speaker notes)](https://docs.google.com/presentation/d/1K1351WhcbIeB3r2O3uwuAcTyZQQOKVIy/edit?slide=id.p9#slide=id.p9), read 6 December 2026; modified 1 December 2026.
- [Canonical selected Scenario A protocol](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/scenario_a_unified_protocol.md); [Week 5 focused presentation outline](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/9834f87968d91d59be24b0ad87e5f813f32255c5/weeks/week-05/week5_focused_presentation_outline.md).
- [SWE-perf pinned source](https://github.com/gke-labs/sweperf/tree/c30c0d6d347d5715a48c543992f90363659fc6ef); [replay.py](https://github.com/gke-labs/sweperf/blob/c30c0d6d347d5715a48c543992f90363659fc6ef/generate-images/replay.py).
- [Substrate benchmark guide](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/docs/guides/benchmarking.md#sweperf-benchmark); [catalog](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/sweperf-images.json); [Django template](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/generated/sweperf-django-11099-template.yaml.tmpl); [driver](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/internal/benchmarking/boomer/sweperf/sweperf.go).
- [EvoCode-Bench pinned README](https://github.com/UniPat-AI/EvoCodeBench/blob/f8fcfaa1c9ad1c5b0bbc433323b587e4ddea2f32/README.md); [dataset](https://huggingface.co/datasets/UnipatAI/EvoCodeBench); [Harbor multi-step format](https://harborframework.com/docs/tasks/multi-step).
- [Liu et al., arXiv:2608.00101v1, Sec. 9.1/Table 8](https://arxiv.org/html/2608.00101v1#S9.T8).

The Week 4 snapshot (canonical commit 0669cd4) remains historical and is not automatically synchronized. This document supplements it with the newer selected Scenario A design and implementation plan; it does not replace the academic master or modify Scenario B/C. Keep protocol changes canonical in Agent_Sandbox_Proposal, pin the source revision, and mirror deliberately. The original 6 December plan did not itself assert image download, Grid'5000 execution, verifier implementation, or measured experiments; subsequent evidence is recorded in the dated status addendum and linked run reports above.