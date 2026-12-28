# Paper Draft Skeleton — Kubernetes Agent Sandbox Lifecycle Benchmark

**Status:** Working collaborative draft (updated 28 December 2026; §§1, 2, 3, 4, and 7 drafted for joint review by Natalia & Bingrui; Abstract, §§5–6, and §8 remain placeholders pending v2 experiments and review).  
**Structural reference:** *KubeCrucible: A Benchmark System for Kubernetes Multi-Cluster Federation Frameworks* (ICPE '27 format, Sections 1–8).  
**Evidence boundary:** Historical v1 10/10 PASS (VM 8/8 + Bare-metal Fast 2/2) is functional feasibility only; formal v2 measurements are pending. Do not write unverified performance claims or pool VM and bare-metal strata.

**Existing source notes to draw from (already in this repo):**
- Research framing & RQs: [`research_framework.md`](./research_framework.md)
- Canonical proposal (Week 4 baseline): [`../../natalia.tex`](../../natalia.tex) & [`../../docs/proposal-technical-appendix.md`](../../docs/proposal-technical-appendix.md)
- Use-case grounding & parameters: [`../../evidence-to-scenarios.md`](../../evidence-to-scenarios.md) & [`../../parameter-rationale.md`](../../parameter-rationale.md)
- Metric specification (38 IDs) & observability critique: [`measurement_contract_v2.md`](./measurement_contract_v2.md), [`existing_metrics_survey.md`](./existing_metrics_survey.md), & [`metrics_and_observability_review_notes.md`](./metrics_and_observability_review_notes.md)
- KubeCrucible methodology review: [`kubecrucible_paper_review_and_benchmark_lessons.md`](./kubecrucible_paper_review_and_benchmark_lessons.md)
- v1 feasibility validation summary: [`../week-06-07/reporting/scenario_a_progress_presentation_outline.md`](../week-06-07/reporting/scenario_a_progress_presentation_outline.md)

---

## Title & Metadata

- **Working Title:** `[Draft here — concise benchmark-system framing, parallel to KubeCrucible]`
- **Authors:** Bingrui Jin, Natalia Naranjo Rodríguez (Supervisor: Chih-Kai Huang — Télécom Paris)

---

## Abstract

`[Draft here (~150–200 words, mirroring KubeCrucible Abstract):]`
1. Context & problem: Kubernetes-based sandboxes for AI agents face lifecycle churn, and existing evaluations lack a unified, state-aware benchmark.
2. What our benchmark system provides: (1) supported architectural/management models across four matched VM configurations, (2) real-world grounded Scenario A (coding-agent continuation with `A0`/`A1`/conditional `A2` modes), (3) justified metrics with explicit `SYS = K + F + S` scope and independent cumulative verification, (4) modular adapter-based architecture.
3. Evaluation scope & key takeaway (respecting current evidence boundary — feasibility vs. formal v2 results).

---

## 1. Introduction

Autonomous AI coding and tool-using agents increasingly interact directly with software environments—editing source repositories, installing dependencies, running test suites, and executing shell commands across multi-turn sessions [1, 2, 3]. Because agent-generated commands can be erroneous or untrusted, each session must run inside an isolated, stateful execution environment—an **agent sandbox**—that protects the host cluster and other tenants while preserving the agent's working files and runtime state. As production cloud deployments standardize on **Kubernetes** for container orchestration [4], a growing ecosystem of Kubernetes-based sandbox platforms has emerged to host these workloads.

However, AI agent sandboxes stress Kubernetes in ways that differ fundamentally from traditional long-running web services or one-off batch jobs. Instead of staying continuously active or terminating immediately after a single script, interactive coding agents exhibit **lifecycle churn**: short, resource-bursty tool invocations [3] separated by prolonged inactivity while awaiting Large Language Model (LLM) inference or human review. Production telemetry from GitHub Copilot reports a median cross-turn container idle gap of **243 seconds** (and a 95th percentile exceeding 90 minutes) [2], while full-stack serving studies such as ARIES find that tool and harness execution can account for up to ~48% of end-to-end agent latency and that frequent snapshot-based suspension incurs substantial overhead [18]. Platforms must therefore balance fast startup and return responsiveness against idle resource consumption, clean reclamation, and verified state preservation.

To address these demands, Kubernetes-based sandbox platforms adopt noticeably different **management models**—ranging from direct native Kubernetes Pods and Kubernetes-native CRD controllers with optional warm pools [8] to external API gateways paired with in-pod execution daemons [11] and specialized stateful actor control planes multiplexing isolated workloads onto shared worker pools [12]. These architectural choices shift operational cost across three distinct layers: common Kubernetes infrastructure (`K`), framework-specific controllers and gateways (`F`), and session-serving runtimes (`S`). Consequently, measuring a single API acknowledgement or Kubernetes `Pod Ready` timestamp cannot explain where latency, memory, or cleanup bottlenecks actually emerge, nor does it verify that an agent's prior workspace state survived an idle period intact.

Existing evaluations leave this cross-architecture question open. Empirical trace studies characterize agent demand [2, 3, 18], systems papers optimize a single provisioning or checkpointing runtime [1, 10, 20], software-engineering benchmarks evaluate LLM accuracy on single-host Docker [15, 16], open sandbox benchmarks compare commercial hosted providers whose hardware and internal cluster telemetry are opaque [21, 22], and Kubernetes benchmarks such as ClusterLoader2 [23], kube-burner [24], and KubeCrucible [5] target stateless Pods or multi-cluster federation rather than stateful, intermittent agent sessions. Moreover, upstream sandbox platforms are evolving rapidly (reaching `v1.0.x`–`1.3.x` releases in late 2026 [9, 11, 13]), so historical or vendor-reported measurements quickly lose comparability across versions and configurations.

To address this gap, we design and feasibility-validate a **controlled, state-aware lifecycle benchmark** for Kubernetes-based AI agent sandboxes on matched Grid'5000 virtual-machine (VM) infrastructure. Rather than producing a universal product leaderboard, our study asks:

> *How do different Kubernetes-based agent sandbox architectures manage session lifecycles, and what trade-offs do they introduce in latency, full-stack resource consumption, and verified state preservation?*

Following our joint engineering roadmap, our initial evaluation prioritizes **Scenario A (Coding-Agent Continuation)** to answer two primary research questions (with concurrent load scalability, **RQ2**, scoped as a planned next-stage extension once Scenario A's measurement foundation is validated):

- **RQ1 (Lifecycle cost placement):** Which client, Kubernetes infrastructure (`K`), framework (`F`), and runtime (`S`) operations and resource costs are induced across the full lifecycle of a verified stateful session?
- **RQ3 (Idle and state trade-offs):** How do native idle policies—and, where supported, explicit suspend/resume mechanisms—trade idle resource consumption against verified return latency and state correctness?

The main contributions of this work are:

- **Architectural taxonomy and modular Kubernetes benchmark:** We classify Kubernetes-managed agent sandbox architectures into concrete management models and implement a reproducible, adapter-based Python benchmark suite (`deploy/` and `benchmark/`) targeting four matched VM configurations: **Native Kubernetes Pod**, **SIGs Agent Sandbox**, **OpenSandbox BatchSandbox**, and **Agent Substrate** (retaining exploratory bare-metal Firecracker evidence separately to preserve fair comparability).
- **Grounded Scenario A protocol and Measurement Contract v2 (working draft):** Combining SWE-Gym-style pre-built task containers [15], deterministic trajectory replay [17], and EvoCode-Bench-style independent cumulative verification [16], we define three controlled Scenario A modes—matched zero-gap control (`A0`), native idle policy (`A1`), and conditional explicit suspend/resume (`A2`)—alongside a justified five-family metric contract adopting full-stack `SYS = K + F + S` scoping, matched no-session baselines, and standard `kube-prometheus-stack` telemetry.
- **End-to-end feasibility validation and methodological hardening:** Through an unbroken 10/10 historical functional validation across VM and bare-metal strata on a real 15-step Django coding trace, we prove end-to-end pipeline feasibility and uncover concrete architectural and measurement findings—including the absence of automatic suspension during native 243 s gaps, sharp cleanup-versus-worker-residency trade-offs, and incompatible v1 cgroup boundaries—that directly motivate our v2 multi-trace evaluation protocol.

The remainder of this paper is organized as follows. Section 2 introduces Kubernetes-based agent sandboxes, our management-model taxonomy, and the evaluated frameworks as of late December 2026. Section 3 presents our real benchmark system architecture, justified metric contract, Scenario A protocol, and execution workflow. Section 4 describes the Grid'5000 evaluation setup, comparability controls, and completed-versus-planned matrices. Section 5 reports our v1 feasibility evidence and placeholder structure for formal v2 results, followed by architectural discussion and threats to validity in Section 6. Section 7 positions our work against related literature, and Section 8 concludes with next steps.

---

## 2. Background

This section introduces the core concepts needed to understand Kubernetes-based sandboxes for AI agents. We first explain how Kubernetes manages workloads and why AI agent sandboxes introduce distinct lifecycle and state-management challenges compared with conventional cloud services. We then classify the architectural management models used to run agent sandboxes on Kubernetes, and finally present the specific open-source frameworks evaluated in this study, reflecting their upstream status as of late December 2026.

### 2.1 Kubernetes-Based Agent Sandboxes

Modern AI coding and tool-using agents do not merely generate text; they iteratively write code, install packages, run tests, inspect files, and execute shell commands on behalf of a user or training loop [1, 2, 3]. Because agent-generated commands can be faulty, destructive, or untrusted, each agent session must run inside an isolated execution environment—an **agent sandbox**—that restricts access to the host system and other users while giving the agent a working filesystem and runtime.

In production cloud infrastructure, **Kubernetes** is the standard open-source orchestrator for running and managing containerized software across clusters of machines [4]. A Kubernetes cluster is divided into two roles: a **control plane** (including the API server, scheduler, controller manager, and etcd state store), which decides where workloads should run and continuously reconciles desired versus actual state, and **worker nodes**, which run the node agent (`kubelet`) and container runtime to execute the assigned workloads. The smallest deployable unit in Kubernetes is a **Pod**—one or more tightly coupled containers sharing a network address and storage volumes.[^1] Kubernetes can also be extended with **Custom Resource Definitions (CRDs)** and custom **controllers**, allowing third-party platforms to introduce new API objects (such as a `Sandbox` or `WorkerPool`) managed through Kubernetes's control loop.[^2]

Historically, Kubernetes was designed primarily for long-running web services (such as APIs that stay continuously active) or batch jobs that run once and exit. AI agent sandboxes break both assumptions and create **lifecycle churn**:

- **Intermittent activity with long idle gaps:** During interactive coding, an agent executes short bursts of shell commands separated by long pauses while waiting for Large Language Model (LLM) inference or human review. Production telemetry from GitHub Copilot reports a median cross-turn idle gap of 243 seconds (and a 95th percentile exceeding 90 minutes) [2], while tool-level studies show sharp, short-lived CPU and memory spikes during active execution [3].
- **High-frequency bursts:** In automated evaluation and agentic reinforcement learning (RL), training harnesses create and destroy thousands to millions of short-lived sandboxes in synchronized batches [1].
- **Stateful continuation:** Unlike stateless web requests, a multi-turn agent expects files created, code edited, packages installed, or processes started in earlier turns to still exist when it returns.

To analyze how different platforms handle this churn without confusing framework-specific terminology, we separate a **logical sandbox** from its **physical execution unit**. A *logical sandbox* is a persistent execution identity visible to the user or agent harness, carrying an expected state contract across its lifetime. A *physical execution unit* is the underlying Kubernetes Pod, container, or lightweight virtual machine that actually consumes CPU and memory on a worker node. Crucially, a logical sandbox does not need to map one-to-one to a single Pod for its entire life: a platform may pre-boot warm Pods ahead of time, destroy a Pod during inactivity and recreate it later on attached storage, or multiplex multiple sandboxes onto a shared worker Pod.

Across all architectures, a stateful agent sandbox traverses five core lifecycle phases:

1. **Acquire:** Allocate and prepare an isolated environment for a logical session until it can execute a verified command (not merely until an API request is accepted or a Kubernetes Pod reports `Ready`).
2. **Execute:** Run deterministic commands or tool invocations inside the sandbox.
3. **Idle (optional):** Remain without incoming workload requests between agent turns or user interactions.
4. **Return (optional):** Resume interacting with the same logical sandbox after an idle period, confirming that the expected state is intact before running new work.
5. **Release:** Terminate the logical identity (**logical deletion**) and return its underlying compute and runtime resources to the cluster (**physical reclamation**).

Two conceptual distinctions are essential for fair comparison and frequently blurred in informal discussions:

- **Idle versus suspended:** *Idle* is a workload condition—no requests are currently arriving. *Suspended* is a platform state transition—the system actively pauses, snapshots, or terminates the underlying compute to release CPU and/or memory. Leaving an active Pod running during a 243-second gap is an idle policy, not suspension.
- **State-continuity tiers:** Different platforms preserve different levels of state across idle or suspend/resume cycles. Following our benchmark contract, we distinguish **Tier 0** (isolated execution of an independently verified command, with no cross-turn persistence guarantee), **Tier 1** (persisted filesystem or database state, such as a workspace preserved on a Kubernetes PersistentVolumeClaim or snapshot), and **Tier 2** (live process and in-memory state restored across suspension, such as full memory checkpoint/restore). Retaining files on disk does not imply Tier 2 process-memory restoration.

These properties explain why benchmarking Kubernetes-based agent sandboxes is a compelling research problem: every platform trades off startup speed, idle resource consumption, control-plane pressure, cleanup latency, and state fidelity differently, yet no single startup-time number reveals where those costs live across Kubernetes, framework controllers, and runtimes.

[^1]: A *Pod* is the smallest deployable computing unit in Kubernetes; containers inside a Pod share network and storage namespaces and are scheduled together on a worker node.
[^2]: A *Custom Resource Definition (CRD)* extends the Kubernetes API with platform-specific object types, while a *controller* watches those objects and reconciles cluster resources to match their declared specification.

---

### 2.2 Sandbox Management Models

Just as multi-cluster federation frameworks adopt distinct coordination patterns (such as Push, Pull, and Offloading [5]), Kubernetes-based agent sandbox platforms differ in *where* they place lifecycle orchestration, request routing, and runtime execution. We organize existing Kubernetes-managed approaches into four primary VM-compatible management models plus one exploratory microVM-worker model (Figure 1). Importantly, these represent **whole-system management models**, not mutually exclusive security isolation mechanisms: multiple models can run standard Linux containers, user-space kernels (such as gVisor), or virtualized runtimes depending on cluster configuration.

**Model 1 — Direct Kubernetes Pod Management (Baseline).** The client or agent harness interacts directly with the native Kubernetes API to create, execute commands in, and delete one standard Pod per logical sandbox. There is no intermediary sandbox controller, gateway, or pooling daemon. Every lifecycle transition goes directly through the Kubernetes API server, scheduler, and `kubelet`. This model minimizes extra framework infrastructure and serves as a clean control baseline, but exposes the full cold-start, scheduling, and Pod-termination overhead of raw Kubernetes on every session and offers no built-in warm pooling or cross-turn hibernation beyond manual storage attachment.

**Model 2 — Kubernetes-Native CRD Controller (with Optional Warm Pool).** A framework extends Kubernetes with sandbox-specific CRDs (such as `Sandbox`, `SandboxClaim`, and `SandboxWarmPool`) reconciled by an in-cluster controller. Instead of creating raw Pods directly, callers declare desired sandbox objects, and the controller manages Pod lifecycle, stable network identity, optional pre-warmed Pod adoption, and declarative state transitions (such as pausing a sandbox by deleting its backing Pod while retaining persistent storage). This model stays tightly integrated with native Kubernetes scheduling, RBAC, and observability, while shifting orchestration cost into controller reconciliation loops, API-server writes, and (when enabled) warm-pool replenishment.

**Model 3 — External Gateway and In-Pod Runtime API over Kubernetes Pods.** A dedicated platform API server and ingress gateway sit in front of Kubernetes, exposing a uniform HTTP/SDK interface for creating sandboxes, executing commands, and managing files. Under the hood, a Kubernetes operator reconciles custom workload resources into Kubernetes Pods that run an embedded execution daemon (such as `execd`) inside each sandbox container. This decouples agent clients from Kubernetes-specific APIs and avoids `kubectl exec` on the hot execution path, at the cost of running persistent gateway/controller services and an in-pod runtime daemon whose CPU and memory overhead become part of every active and idle sandbox.

**Model 4 — Specialized Stateful Actor Control Plane with Shared Worker Pools.** Rather than creating and destroying a Kubernetes Pod for every sandbox session, the platform decouples logical agent identities (**actors**) from physical compute. Kubernetes is used primarily to manage a standing pool of pre-started **WorkerPool** Pods, while a specialized control plane, node daemon, and application router schedule actors onto those workers inside stronger per-actor isolation boundaries (such as gVisor or microVMs) and support snapshotting actor memory and disk state to object storage. This model can make logical creation, resumption, and actor deletion very fast by bypassing per-session Kubernetes Pod scheduling, but introduces a substantial specialized control plane, proxy/routing hops, and standing resident worker capacity that must be accounted for fairly.

**Model 5 — Multi-Instance MicroVM Worker under Kubernetes (Exploratory, Bare-Metal Stratum).** A hybrid model uses Kubernetes to manage long-lived worker Pods (e.g., *Fastlet* daemons) that host multiple hardware-virtualized microVMs (such as AWS Firecracker) per node, using copy-on-write storage and template snapshots to boot isolated guest kernels without involving the Kubernetes scheduler on each sandbox request. Because each microVM carries its own Linux kernel and requires host virtualization and specialized filesystem primitives (KVM, TUN devices, and copy-on-write filesystems such as XFS reflink), this model imposes hardware and cluster prerequisites that differ fundamentally from standard VM-based Kubernetes deployments.

> **Planned Figure 1 — Sandbox Management Models on Kubernetes:** *Side-by-side architectural schematic of Models 1–4 (with Model 5 clearly marked as the separate bare-metal exploratory stratum), using three consistent color-coded layers corresponding to our Measurement Contract v2 resource scopes: **K** (common Kubernetes control plane & node services), **F** (framework-specific controllers, gateways, and routers), and **S** (session-serving Pods, in-pod daemons, shared WorkerPools, or microVM workers).*

---

### 2.3 Evaluated Sandbox Frameworks

We ground our study in five concrete Kubernetes-managed configurations spanning the management models above. Because these projects are actively evolving—with major API graduations and runtime updates landing throughout late 2026—benchmarking requires pinning exact versions rather than relying on historical or vendor-reported numbers.

**Native Kubernetes Pod (Model 1, Baseline).** Using upstream Kubernetes directly (`v1/Pod` resources without a sandbox framework) provides our reference baseline [4]. Upstream Kubernetes itself continues to evolve around native workload security—for instance, native X.509 workload identity APIs (`PodCertificateRequest`, KEP-4317, and `ClusterTrustBundle`, KEP-3257) graduated to General Availability in Kubernetes v1.37 [6, 7], while our matched VM testbed runs pinned Kubernetes v1.36.2 with these gates enabled for cross-platform compatibility. Measuring Native Pod isolates what raw Kubernetes already pays for Pod scheduling, execution, idle residency, and termination.

**Kubernetes SIGs Agent Sandbox (Model 2).** Maintained under Kubernetes SIG Apps (`kubernetes-sigs/agent-sandbox`) [8], Agent Sandbox provides Kubernetes-native primitives for isolated, stateful, singleton agent workloads. Its API graduated from experimental `v1alpha1` to `agents.x-k8s.io/v1beta1`, reaching the `v1.0.x` release line (e.g., `v1.0.14`–`v1.0.15` in late 2026) with `v1alpha1` removed and official OCI Helm charts published [9]. Core resources include `Sandbox` (a singleton workload with stable network identity), `SandboxTemplate`, `SandboxWarmPool` (pre-booted idle Pods to reduce cold-start latency), and `SandboxClaim` (binding a request to a warm Pod or falling back to cold creation) [8, 10]. To support pause/resume lifecycles, the API replaced legacy replica scaling with a declarative `spec.operatingMode` (`Running` vs. `Suspended`), where suspending terminates the backing Pod to free node compute while preserving the `Sandbox` resource and attached PersistentVolumeClaims (PVCs) under configurable retention policies (`persistentVolumeClaimRetentionPolicy.whenDeleted`) [9]. Recent `v1.0.x` releases also introduced Sandbox UID-based Service routing, tighter router loopback checks, warm-pool replica-accounting fixes, and cloud Pod-snapshot SDK extensions [9].

**OpenSandbox BatchSandbox (Model 3).** OpenSandbox (`opensandbox-group/OpenSandbox`) is an open-source multi-language sandbox platform exposing a unified HTTP control-plane API, client SDKs (Python, TypeScript, Go, Java/Kotlin, C#), and ingress gateway backed by pluggable execution providers [11]. Under its Kubernetes `BatchSandbox` provider (`batchsandboxes.sandbox.opensandbox.io`), an operator (`BatchSandboxReconciler`) manages Pod-backed sandboxes—optionally drawing from a pre-warmed pod `Pool`—and injects an in-pod `execd` daemon to execute commands and file operations through the OpenSandbox API [11]. Active development through the `1.3.x` release line (late December 2026) added stateless HMAC-SHA256 derivation for inbound `secureAccess` tokens (replacing plaintext token annotations), W3C OpenTelemetry tracing integration, and synchronized SDK releases [11].

**Agent Substrate (Model 4).** Agent Substrate (`agent-substrate/substrate`) is a zero-trust, Kubernetes-native runtime engineered for high-density stateful AI agents [12]. Built around the `ate.dev/v1` API and the `kubectl-ate` CLI, it separates Kubernetes-managed `WorkerPool` Pods from Substrate-managed `ActorTemplate` and persistent `Actor` objects, coordinating execution through its own API server (`ateapi`), controller (`atecontroller`), node daemon (`atelet`), and zero-trust network router/egress gateway (`atenet`) [12]. Actors execute inside sandboxed isolation boundaries—supporting **gVisor** (`runsc`) or **Kata / Cloud Hypervisor** microVMs—and can be checkpointed to object storage (preserving memory and filesystem state) and restored onto any warm worker via explicit `SuspendActor` / `ResumeActor` operations [12]. Its `v1.1.0` release (late 2026, following `v1.0.x`) upgraded sandbox runtimes to gVisor `20261207.3` (SandboxConfig v9) and Kata 4.4.0 / Cloud Hypervisor v53.1, tightened default worker-pool `NetworkPolicy` egress rules, added IPv6 actor networking and WebSocket egress support, and introduced preview support for `ExternalVolumes` and volume snapshots [13]. Crucially, whether idle hibernation occurs automatically or requires an explicit client call depends on deployment policy and version, making native-idle observation versus explicit suspension an empirical question rather than an assumption.

**OpenSandbox + Fast Sandbox (Model 5, Exploratory — Paused for Primary VM Scope).** Fast Sandbox (`opensandbox-group/fast-sandbox`, tracked on a rolling `main` branch under `sandbox.fast.io/v1alpha2` and shipped through the umbrella `OpenSandbox` `1.2`/`1.3` release lines) integrates **AWS Firecracker** microVMs as a high-speed execution backend under OpenSandbox [11, 14]. Rather than scheduling a Pod per sandbox, Kubernetes manages `SandboxPool` **Fastlet** worker Pods that clone pre-built `SandboxTemplate` root filesystems (via XFS reflink and OverlayBD/S3 artifact stores) and launch per-sandbox microVMs, with recent `1.3.x` enhancements adding parallelized read-only volume fanout and rootfs-only snapshot capture [11, 14]. We deployed and functionally validated Fast Sandbox end-to-end on bare-metal Grid'5000 nodes (where `/dev/kvm`, `/dev/net/tun`, and XFS reflink are available natively). However, because Fast Sandbox ran on a distinct bare-metal hardware and Kubernetes stratum (`v1.31.13`) whereas the other four configurations run on matched virtual-machine clusters (`v1.36.2`), pooling its measurements with VM results would confound architectural effects with infrastructure differences. Accordingly, our primary next-stage evaluation targets the **four matched VM configurations** (Native Pod, SIGs Agent Sandbox, OpenSandbox BatchSandbox, and Agent Substrate), while preserving the Fast Sandbox adapter and bare-metal feasibility evidence separately until a fair common environment is established.

Other sandbox ecosystems exist outside Kubernetes—including hosted commercial services such as E2B, Modal, and cloud-managed dynamic sessions, as well as standalone container or microVM runners without Kubernetes control planes. Because hosted services do not expose matched physical hardware, cluster control planes, or internal resource telemetry, they are outside the controlled scope of this Kubernetes benchmark.

---

## 3. Benchmark System Design

To evaluate our four matched virtual-machine (VM) Kubernetes configurations (**Native Kubernetes Pod**, **SIGs Agent Sandbox**, **OpenSandbox BatchSandbox**, and **Agent Substrate**) under identical task semantics and verifiable resource boundaries, we built a modular Python benchmark suite backed by reproducible Grid'5000 deployment and validation tooling. Rather than adopting a federation-specific harness, we use KubeCrucible's paper organization [5] only as a methodological and presentation guide, while grounding our system architecture in our own implemented codebase (`deploy/` and `benchmark/`) and our Weeks 9–10 v2 roadmap. Where relevant to workload packaging and independent grading, our task-environment design also draws on **SWE-Gym's** tiered containerized testbed and decoupled verifier pattern [15].

Because our benchmark is actively transitioning from its validated **v1 feasibility pipeline** (10/10 historical functional pass on a single coding trace) to **v2** (workload-independent manifests, calibrated `K/F/S` telemetry, and multi-trace Scenario A runs), this section explicitly distinguishes **what is already implemented in our repository** from **the planned v2 extensions currently under joint review**—following our 21 December engineering roadmap checkpoints.

### 3.1 Real System Architecture

Figure 2 illustrates our six-layer benchmark architecture as implemented in this repository, separating infrastructure provisioning from preflight/orchestration, driver execution, platform adaptation, independent verification, and telemetry/offline gating:

1. **Cluster Provisioning & Platform Deployment (`deploy/` — outside the timed driver).** Infrastructure is provisioned independently of the benchmark driver on Grid'5000 (`rennes`/`paradoxe`) using **EnOSlib** and **Ansible** (`deploy/cluster-enoslib` and `deploy/cluster-enoslib-day`), guarded by automated day/night walltime compliance checks (`g5k_policy.py`). Every VM cluster runs an identical control-plane VM and worker VM (8 vCPU, 16 GiB RAM each; Debian 13; Kubernetes `v1.36.2`; Cilium `1.20.2`), onto which each platform installer (`deploy/agent-sandbox`, `deploy/opensandbox`, `deploy/substrate`) deploys pinned software before any benchmark begins.
2. **Preflight, Campaign Orchestration & Provenance Gates (`benchmark/scripts/`, `benchmark/run.py`, `benchmark/validation/`).** Before any session starts, fail-closed preflight tools (`placement_preflight.py`, `capacity_preflight.py`, `runtime_env.py`) verify that the dedicated worker node is schedulable with sufficient allocatable memory, pin every platform's workloads onto that worker (including applying a `BatchSandbox` ConfigMap overlay that strips OpenSandbox's default control-plane toleration), and keep credentials strictly isolated from orchestration flags (`GIT_SHA`, `APPROVE_REPEATS`). The campaign runner (`run_controlled_matrix.sh` calling `benchmark/run.py`) executes cells sequentially, preserves every cell's raw outputs off-node immediately upon completion (failing closed if preservation fails), and passes each run through automated event-evidence acceptance (`acceptance.py`) and versioned validation gates (`gate.py`).
3. **Common Benchmark Driver (`benchmark/scenarios/scenario_a.py`).** A single Python driver (`ScenarioADriver`) drives all four platforms from one monotonic clock. Its core execution loop runs: `acquire` → runtime trace-digest check → multi-cycle command replay → optional idle window (with transport pause and passive observation) → post-idle return and prior-state re-verification → `release` with logical deletion and physical reclamation checks.
   - *Planned v2 refactor (Dec 21 P0 checkpoint):* In the current v1 codebase, `ScenarioADriver` hardcodes the four step ranges and verifier for `django__django-11099`. Our v2 design moves image/trace digests, variable segment boundaries, verifier selection, and per-operation deadlines into a declarative **Workload Manifest** so that onboarding additional real traces requires zero edits to the driver or metric logic.
4. **Native Platform Adapters (`benchmark/adapters/`).** A minimal Python protocol (`PlatformAdapter` in `base.py`) hides framework-specific APIs behind uniform lifecycle hooks (`acquire`, `execute_range`, `status`, `health`, `read_workspace`, `observe_lifecycle`, `sample_resources`, `pause_transport`/`ensure_transport`, optional `suspend_sandbox`/`resume_sandbox`, and `release_with_reclaim`). Each adapter intentionally exercises its platform's **native path**—never hiding transport or routing costs:
   - *Native Pod (`native_pod.py`):* Direct `v1/Pod` (Guaranteed QoS, pinned to worker) accessed via `kubectl port-forward` HTTP and `kubectl exec`, with SSH pod `cgroup v2` sampling and reclaim probes.
   - *SIGs Agent Sandbox (`agent_sandbox.py`):* `agents.x-k8s.io/v1beta1` `Sandbox` CR (Guaranteed QoS, pinned to worker) accessed via stateless `kubectl exec` into the backing Pod, with SSH pod `cgroup v2` sampling and reclaim probes.
   - *OpenSandbox BatchSandbox (`opensandbox_batch.py` + `opensandbox_base.py`):* Official OpenSandbox Python SDK (`1.3.0`) managing `BatchSandbox` CRs and executing commands through the in-pod `execd` daemon; closes the local SDK client during idle (`pause_transport`) and switches to strictly passive `kubectl` CR/Pod inspection + SSH pod `cgroup v2` sampling so observation never wakes the sandbox.
   - *Agent Substrate (`substrate.py`):* Manages `ate.dev/v1` `WorkerPool` (gVisor) and `ActorTemplate` resources via `kubectl-ate` (`create`, `resume`, explicit `suspend`, `delete`), routes workload HTTP calls through `kubectl-ate proxy`, performs independent workspace inspection via host-side `runsc exec`, and samples the worker-pod `cgroup v2` via SSH (explicitly tagging this boundary as shared worker-pod rather than isolated actor).
5. **SWE-Gym-Style Containerized Workloads & Independent Cumulative Verifier (`benchmark/workloads/sweperf/`, `benchmark/verifiers/`).** Following **SWE-Gym's** reproducible environment model [15]—which packages software-engineering tasks into tiered, pre-built container images (base OS/runtime → repository dependencies → instance testbed checked out to a pinned commit) paired with an independent automated test harness—our workload image encapsulates a real repository commit, deterministic command trace, and lightweight HTTP replay service (`gke-labs/sweperf` [17] wrapped by `status_api_shim.py` to expose strict per-job `exit_code` and `completed_step`). Rather than trusting replay HTTP status or Kubernetes `Pod Ready`, our independent verifier (`django_11099.py` + `assertion_manifest.yaml`) enforces **cumulative multi-turn checks** (inspired by SWE-Gym [15] and EvoCode-Bench [16]): checking file creation/removal, source-code edits, negative controls, contiguous trace progress, and live in-sandbox functional test execution, while cleanly separating *transport failures* from *application state loss*.
6. **Event Recording, Telemetry & Offline Analysis (`benchmark/metrics/` and v2 telemetry upgrade).**
   - *Implemented (v1):* `EventRecorder` (`recorder.py`) streams monotonic JSONL events (`events.jsonl`), `cgroup_sample.py` reads node-level `cgroup v2` counters (`cpu.stat`, `memory.current`) over SSH, `resources.py` performs gap- and reset-aware trapezoidal integration over idle windows (never zero-filling missing data), and `extract_cell_metrics.py` + `acceptance.py` evaluate runs offline.
   - *Planned v2 upgrade (Dec 21 P1 checkpoint):* Add a versioned v2 event schema and offline analyzer (keeping v1 artifacts readable), validate standard **`kube-prometheus-stack`** (kubelet/cAdvisor + Prometheus continuous scraping) alongside `cgroup v2` cross-checks for full `K/F/S` coverage, and include an explicit **Grafana checkpoint**: stripped-down `kube-prometheus-stack` (Alertmanager disabled, Prometheus + Grafana pinned to the control-plane or a dedicated monitoring VM so instrumentation `B` never starves the 16 GiB worker) enables Grafana during pilots for live visual sanity-checks of `K/F/S` baselines and anomalies, while canonical benchmark metrics are computed offline from exported raw time series and driver events rather than PromQL dashboards (because Grafana is a visualization UI over PromQL, kubelet's embedded cAdvisor refreshes on a hardcoded 10–15 s housekeeping cycle suited to steady windows rather than 1–3 s sub-phases, and PromQL `rate()`/`increase()` extrapolate across window boundaries). Effective sampling frequency, `K/F/S/B` resource boundaries, and monitoring overhead (`B`) will be validated empirically in an authorized pilot before freezing the measurement settings.

> **Planned Figure 2 — Real Benchmark System Architecture:** *Block diagram of our actual repository architecture (`deploy/` Grid'5000 EnOSlib provisioning → `benchmark/` Preflight & Matrix Orchestrator → `ScenarioADriver` + Workload Manifest → Four Native VM Adapters → SWE-Gym-Style Tiered Task Container & Independent Cumulative Verifier → `EventRecorder` + `kube-prometheus-stack` / `cgroup v2` Telemetry → Offline Acceptance Gate & Analyzer).*

---

### 3.2 Performance Metrics, Resource Scope, and Design Justifications

A central criticism of ad-hoc sandbox benchmarks—and of our own early v1 tables—is that metrics can appear arbitrary if their origin, formula, unit, and system boundary are not justified from first principles. To resolve this, we drafted **Measurement Contract v2** (retaining the full 38-metric specification as our general benchmark contract while prioritizing a compact ~10-metric core subset—`LC02/05/06/10/11`, `RC01/02/03` + `RC06/07`, `CP01/03`, and `QR01/04/05`, plus conditional `LC08/09` and `RC08/09` for `A2`—for Scenario A implementation and primary reporting). Every metric choice is grounded in published Kubernetes and agent-benchmark literature [1, 3, 5, 10, 17, 18, 19, 20] and motivated by concrete anomalies observed during v1 validation:

**1. Why Full-Stack Scope (`SYS = K + F + S`) + Matched No-Session Baselines Instead of Workload-Only Cgroups?**
In v1 validation, sampling only a Pod or worker cgroup produced structurally incomparable boundaries: Native Pod and SIGs Agent Sandbox measured a single workload Pod, OpenSandbox BatchSandbox included its in-pod `execd` daemon, and Agent Substrate measured an entire shared gVisor `WorkerPool` Pod. Drawing on KubeCrucible's explicit component scoping [5]—and extending it because sandbox runtimes place active machinery inside session pods/workers—we partition every monitored host and container component into four non-overlapping scopes:
- **`K` (Common Kubernetes Infrastructure):** API server, `etcd`, scheduler, controller manager, `kubelet`, `containerd`, and CNI.
- **`F` (Framework Management):** Dedicated sandbox controllers, gateways, routers (`atenet`), and state/storage services.
- **`S` (Session-Serving Runtime):** Workload Pods, in-pod daemons (`execd`), warm-pool capacity, or whole shared `WorkerPool` Pods (counted once, never split artificially or double-counted).
- **`B` (Benchmark Instrumentation):** Driver, passive observers, Prometheus, and optional pilot Grafana (measured separately and excluded from `SYS`).

Reporting **`SYS = K + F + S`** alongside the `K`/`F`/`S` breakdown prevents frameworks from appearing "cheap" merely by shifting work into shared controllers or worker pools. Recording **matched pre-run and post-run no-session baselines** in the same experiment block then allows estimating incremental session cost (`RC06`, `RC07`) fairly without misattributing a shared worker to a single actor.

**2. Why These Specific Metric Families and Units? (Decision-by-Decision Justification)**

| Metric Family (Draft v2 IDs) | Proposed Primary Metrics & Units | Justification & Evidence Origin |
| --- | --- | --- |
| **Lifecycle Latency** (`LC01`–`LC11`, ms on single driver clock) | *Time to First Verified Command* (`LC02`), *Verified Segment* (`LC05`), *Verified Continuation* (`LC06`), *Logical Deletion* (`LC10`); diagnostics include *Ready* (`LC01`), *Physical Reclaim* (`LC11`), and conditional *Suspend/Resume* (`LC08`–`LC09`). | **Why not `Pod Ready`?** Sandman [1], KubeCrucible [5], and SWE-Gym [15] show API acceptance and `Pod Ready` do not guarantee a working runtime or preserved state—hence a common non-mutating nonce probe (`LC02`) and prior-checkpoint re-check (`LC06`). **Why split `LC10` vs. `LC11`?** Our v1 runs showed persistent-worker platforms delete logical actors in <0.5 s while keeping workers resident, whereas Pod-per-session platforms take >30 s to reclaim cgroups. |
| **Resource Consumption** (`RC01`–`RC11`, `mCPU` & `MiB`) | *Average CPU* (`RC01`, `mCPU`), *Average Working Set* (`RC02`, `MiB`), *Sampled Peak Working Set* (`RC03`, `MiB`), and *Incremental CPU/Mem* (`RC06`–`RC07`) over matched baselines; `container_memory_rss` logged alongside working set as a diagnostic pair; *CPU-s* (`RC04`) & *GiB·s* (`RC05`) kept auxiliary; conditional *Idle Savings* (`RC08`–`RC11`). | **Why switch from v1 `CPU-s` / `GiB·s` to `mCPU` & Working-Set `MiB`?** `mCPU` and `MiB` working set (`container_cpu_usage_seconds_total` and `container_memory_working_set_bytes`) are standard Kubernetes/cAdvisor metrics familiar to practitioners and reviewers, directly addressing supervisor feedback on v1 integrals while preserving integrals as auxiliary cost metrics across differing durations. Logging `container_memory_rss` alongside working set separates heap from `active_file` page cache and gVisor `memfd`/Sentry effects. |
| **Correctness & Reliability** (`QR01`–`QR06`, % + counts) | Mutually exclusive *Verified Unit Success* (`QR01`) vs. *Failure / Timeout / Incomplete* (`QR02`), *Checkpoint Pass* (`QR03`), *State Preservation* (`QR04`), *Cleanup Success* (`QR05`), conditional *Transition Success* (`QR06`). | **Why mandatory alongside latency?** Fast failures or silent state loss look artificially fast if dropped from latency plots (a flaw flagged in SWE-perf [17] and Sandman [1]). Every offered unit is accounted for; unsupported mechanisms are `N/A`, never `0`. |
| **Control-Plane Overhead** (`CP01`–`CP04`, phased activation) | *API Write-Class Requests* (`CP01`, `apiserver_request_total` for `CREATE`/`UPDATE`/`PATCH`/`DELETE`) and *Management CPU* (`CP03`), raw and per verified unit (`CP02`, `CP04`). | **Why track API writes & CP CPU?** SIGs tuning docs [10] and KubeCrucible [5] show controller reconciliation, warm-pool churn, and API contention can dominate control-plane cost. Following our Dec 21 roadmap, `CP` metrics are implemented only once API-counter telemetry is validated—never reported as placeholder zeros. |
| **Load Response** (`SC01`–`SC06`, reserved for future concurrency) | *Offered Rate* (`SC01`), *Verified Throughput* (`SC02`), *Completion Latency* (`SC04`), *Burst Makespan* (`SC05`). | Defined in the unified v2 contract so future concurrent/burst extensions reuse the exact same schema without redesign, but intentionally **deferred** until Scenario A's single-session lifecycle, resource, and correctness pipeline is validated (Dec 21 roadmap). |

**3. Guaranteeing Cross-Platform Comparability ("When and How We Measure").**
Because our four platforms execute fundamentally different internal steps during creation, transport, and deletion, naive per-API timers easily produce apples-to-oranges comparisons—a pitfall we directly uncovered when auditing our v1 adapters (for example, v1 `acquire` ended at `Sandbox Ready=True` on SIGs Agent Sandbox without checking `/health`, while Native Pod and Agent Substrate polled at `2 s` intervals instead of `0.5 s`, ran setup/version queries inside the timer, and included hardcoded proxy retry sleeps of `0.5 s` and `2.0 s`; meanwhile, Pod-based `cleanup` waited `30 s` on default `terminationGracePeriodSeconds` because PID 1 lacked a `SIGTERM` handler). To ensure fair comparison in v2, every adapter must obey five strict boundary rules:

- **One common start/end boundary (`LC02`):** Every latency timer starts immediately before the per-session request (`acquire_request`, `segment_request`, `return_request`, `release_request`) and ends only at the same independently observed semantic milestone—never at CRD `Ready` or API acknowledgement alone.
- **Setup & instrumentation strictly outside timed paths:** One-time preparation (namespaces, `WorkerPool`/`ActorTemplate` creation, version queries, placement audits, and `trace_sha256` checks) executes outside `LC02` and `LC05`, never inside them.
- **Uniform observation cadence (zero hardcoded adapter sleeps):** All adapters use identical fast polling/backoff or event-driven Kubernetes `WATCH` conditions rather than mismatched `0.5 s` vs. `2.0 s` sleeps or hardcoded proxy waits.
- **Normalized termination & explicit warm/cold disclosure:** The common replay entrypoint handles `SIGTERM` cleanly (eliminating artificial 30 s PID-1 timeouts) while logical deletion (`LC10`) and physical reclamation (`LC11`) are reported separately; standing warm capacity (such as Agent Substrate's resident `WorkerPool`, or optional warm pools on SIGs/OpenSandbox) is declared explicitly and charged continuously inside `SYS = K + F + S`.
- **Matched `A0` zero-gap control for transport symmetry:** Platform-native transport paths (`port-forward`, `kubectl exec`, `execd` SDK, `kubectl-ate proxy`) are preserved honestly as part of end-to-end latency, while running `A0` (zero-gap control) alongside `A1` (native idle) separates constant client-transport overhead from true idle-return cost.

**4. Validity and Small-Sample Rules.**
Missing telemetry invalidates the affected window rather than zero-filling gaps; counter resets split intervals rather than corrupting deltas; independent sessions (not correlated idle gaps inside one session) are the unit of repetition; and cells with fewer than 100 verified observations report raw/sorted values, median, range, and outcome counts rather than unstable P95/P99 tail claims.

---

### 3.3 Focused Benchmark Scenario: Scenario A (Coding-Agent Continuation)

Consistent with our 21 December engineering roadmap—which prioritizes the four matched VM platforms and **Scenario A** first without permanently excluding Scenario B (concurrent load scalability) from the broader research framework—this benchmark phase concentrates on **Coding-Agent Continuation**, directly answering **RQ1 (lifecycle cost placement)** and **RQ3 (idle and state trade-offs)**.

**Real-World Grounding.** Interactive AI coding agents alternate between short, resource-bursty tool invocations and long periods of inactivity while awaiting LLM inference or human review. Production telemetry from GitHub Copilot documents a median cross-turn container idle gap of **243 seconds** (with P95 exceeding 90 minutes) [2], while AgentCgroup [3] and ARIES [18] demonstrate sharp tool-level CPU/memory variation and trajectory overhead. To capture authentic stateful software-engineering work without placing nondeterministic LLM inference on the timed path, Scenario A replays real multi-step coding trajectories packaged in SWE-Gym-style testbed containers [15, 17] and evaluates cumulative workspace and functional correctness across interruptions, following EvoCode-Bench's multi-turn verification philosophy [16].

**Workload Structure and Planned Multi-Trace Suite.** A Scenario A session executes a manifest-defined coding trace partitioned into sequential execution segments separated by controlled inter-segment gaps:

- **Validated Reference Trace (`django__django-11099`, 15 steps, 4 cycles):** Our existing v1 feasibility baseline replays a real 15-command SWE-bench Verified trajectory fixing Django issue #11099 across four segments (`1–4`, `5–8`, `9–12`, `13–15`) separated by three 243 s gaps. Independent cumulative checkpoints (`V1`–`V4`) verify both *persistent edits* (creating helper scripts, replacing the username regex `^[\w.@+-]+$` with `\A[\w.@+-]+\Z`, and executing an in-sandbox `ASCIIUsernameValidator` test accepting `'alice'` and rejecting `'alice\n'`) and *stateful cleanup* (verifying that temporary helper scripts are intentionally deleted in Cycle 4 while the fix remains intact).
- **Planned v2 Multi-Trace Expansion (Dec 21 P1 checkpoint):** Because a single Django trace is insufficient to generalize across coding workloads, our v2 workload manifest decouples step ranges and verifier definitions from the driver so we can onboard **two additional real repository traces** (with distinct step counts, filesystem/dependency profiles, and independent cumulative verifiers) using the exact same runner, metrics, and offline analyzer. Trace-derived inputs (command sequences and the 243 s Copilot median motivation) are kept strictly distinct from synthetic parameters (configured idle durations).

**Three Controlled Experimental Modes (`A0`, `A1`, `A2`).** Our v1 validation revealed two methodological confounds: (1) v1 `reference` mode ran 4 checkpoint verifications without transport pause/resume whereas `idle` mode ran 7 verifications plus 3 transport reconnects, conflating instrumentation overhead with idle recovery; and (2) none of the evaluated platforms auto-suspended during native 243 s gaps (Agent Substrate requires an explicit `SuspendActor` call). Scenario A in v2 therefore cleanly separates three modes (Table 1):

- **`A0` — Matched Zero-Gap Control:** Executes the exact same segments, client transport pause/reconnect handling, and prior-checkpoint re-verifications as `A1`, but with **zero programmed wait** (recording actual elapsed gap). This isolates pure transport and verification overhead from true idle effects.
- **`A1` — Native Idle Policy (Primary RQ3 Comparison):** Holds each declared application idle gap (243 s baseline, plus a longer sensitivity duration selected *only after* auditing actual platform TTL/timeout policies) with **no forced suspend/resume** and strictly passive observation. Any observed native state transition is recorded; staying active is a valid empirical outcome, not a zero-millisecond suspension.
- **`A2` — Conditional Explicit Suspend/Resume (Mechanism Experiment):** Run separately *only* on platforms exposing an explicit state-preserving suspension interface (e.g., Agent Substrate `SuspendActor`/`ResumeActor` for Tier 2 memory+disk restore, or SIGs Agent Sandbox `operatingMode: Suspended` with PVC retention for Tier 1 disk-only persistence). It measures suspension (`LC08`), resume (`LC09`), verified continuation (`LC06`), and both residence-only and end-to-end resource trade-offs (`RC08`–`RC11`). Platforms without an eligible mechanism are marked `N/A`.

| Lifecycle Step | `A0` — Matched Zero-Gap Control | `A1` — Native Idle Policy | `A2` — Explicit Suspend/Resume (Conditional) |
| --- | --- | --- | --- |
| **`Acquire` & First Probe** | Provision logical sandbox; verify *Service Ready* + *First Verified Command* (`LC02`) | Same | Same |
| **Segment Execution & Verify** | Replay manifest segment; run cumulative post-segment assertions (`LC05`, `QR03`) | Same | Same |
| **Inter-Segment Gap** | Same transport pause handling; **0 s programmed wait** (record actual gap) | Pause transport; hold programmed idle $D$ (e.g., 243 s) with **passive observation only** (no forced suspend) | Pause transport; invoke native **suspend**, confirm `suspended` (`LC08`), wait $D$ from confirmation |
| **Return & Prior-State Check** | Re-establish transport; re-verify previous checkpoint before next segment (`LC06` baseline) | Re-establish transport; re-verify prior checkpoint + identity (`LC06`, `QR04`) | Invoke native **resume** (`LC09`), confirm readiness, re-verify prior checkpoint under declared state tier (`LC06`, `QR04`) |
| **`Release` & Reclaim** | Delete logical identity (`LC10`); confirm physical resource reclamation (`LC11`, `QR05`) | Same | Same |
| **What It Isolates** | Pure transport + re-verification overhead without idle residence | True cost & behavior of each platform's **default native idle policy** | Latency vs. resource-saving trade-off of **explicit suspension** (only where supported) |

*Table 1: Controlled Scenario A experimental modes across the four matched VM platforms.*

---

### 3.4 Benchmark Execution Workflow and v2 Readiness Gates

Figure 3 summarizes the end-to-end execution workflow of a Scenario A campaign, aligning our implemented `run_controlled_matrix.sh` pipeline with the Dec 21 v2 readiness checkpoints:

1. **Freeze Configuration & Preflight Checks:** Pin the Workload Manifest (image/trace digests, segment definitions, assertions, deadlines) and verify clean Git/provenance metadata (resolving the control-plane Git metadata preflight check offline per Dec 21 P0), worker node placement pinning (`placement_preflight.py`), allocatable capacity (`capacity_preflight.py`), and clock synchronization.
2. **Prepare Target Platform & Telemetry:** Deploy the pinned VM platform configuration and `kube-prometheus-stack` monitoring endpoints, freezing the non-overlapping `K/F/S/B` component scope manifest (with optional Grafana isolated in `B` during diagnostic pilots).
3. **Capture Pre-Run No-Session Baseline:** Record a matched no-session resource and API-activity window with zero active logical sessions under the same native pool/cache policy.
4. **Start Passive Monitoring & Monotonic Event Logging:** Begin continuous telemetry scraping and `events.jsonl` recording before the first `acquire_request`.
5. **Execute Scenario A Lifecycle (`A0`, `A1`, or conditional `A2`):** `ScenarioADriver` invokes the target Platform Adapter through `acquire` → *First Verified Command* → sequential segments + cumulative checkpoints → inter-segment gap (zero-gap, passive native idle, or explicit suspend/resume) → prior-state return re-verification → `release`.
6. **Confirm Logical Deletion & Physical Reclamation:** Verify authoritative identity removal (`LC10`) and physical cgroup/actor-directory reclamation (`LC11`) before ending the session.
7. **Preserve Raw Artifacts Off-Node (Fail-Closed):** Immediately copy raw event logs, console logs, telemetry exports, and metadata off the ephemeral control-plane node to durable storage after every cell (halting on copy/verification error).
8. **Capture Post-Run Baseline & Detect Drift/Leaks:** Record a matched post-run no-session window to confirm cleanup left no lingering session resources and to quantify baseline drift.
9. **Run Offline Acceptance & Separately Versioned v2 Validation Gate:** Evaluate workload correctness, measurement completeness, counter/window validity, and paired baselines offline. Rather than silently relaxing the historical five-platform v1 gate (preserved intact), v2 requires a **separately versioned four-platform validation gate** (8 cells per workload: `A0`/`reference` + `A1` native idle across Native Pod, SIGs Agent Sandbox, OpenSandbox BatchSandbox, and Agent Substrate; `A2` gated separately) followed by authorized targeted pilots before any formal repeated campaign (`APPROVE_REPEATS`) is unlocked.

> **Planned Figure 3 — Scenario A Execution & Gating Workflow:** *End-to-end sequence connecting Grid'5000 EnOSlib VM Provisioning, Preflight & Baseline Capture, `ScenarioADriver` + Native Adapter + Independent Verifier loop, Passive `kube-prometheus-stack` / `cgroup v2` Telemetry, Fail-Closed Off-Node Preservation, and Offline v2 Acceptance/Gate Analysis.*

---

## 4. Evaluation Setup

This section describes the controlled Grid'5000 experimental environment, pinned framework configurations, comparability controls, and workload provenance currently implemented in our repository, while explicitly separating what was executed in our **v1 functional validation** from what remains planned for **v2 formal experiments**.

### 4.1 Testbed and Software Stack

All primary experiments run on dedicated physical servers in the **Grid'5000** `rennes` testbed (`paradoxe` cluster), provisioned via **EnOSlib** and **Ansible** (`deploy/cluster-enoslib` and `deploy/cluster-enoslib-day`) under automated Grid'5000 day/night usage-policy enforcement (`deploy/g5k_policy.py`) and reservation-scoped ephemeral SSH credentials (`02-prepare.sh`).

- **Matched VM Cluster Topology (Implemented):** Each reservation provisions one Kubernetes cluster consisting of **one control-plane VM** and **one worker VM** on a single physical `paradoxe` host, each allocated **8 vCPUs and 16 GiB RAM** from a shared Debian 13 virtual-machine image (`debian13-k8s-large.qcow2`) with swap disabled. Both nodes run **Kubernetes `v1.36.2`** (`kubeadm`), **containerd `2.3.1`**, and **Cilium `1.20.2`** as the Container Network Interface (CNI) plugin (with the Cilium operator pinned to a single replica on the control-plane node).
- **Driver Environment (Implemented):** The benchmark driver runs on **CPython `3.14.11`** with locked Python dependencies (`PyYAML==6.0.3`, `opensandbox==1.3.0`).
- **Monitoring Stack (v1 Implemented vs. v2 Planned):** In the validated v1 pipeline, the driver records monotonic event timestamps (`events.jsonl`) and samples host-side `cgroup v2` counters (`cpu.stat`, `memory.current`) on the worker node over SSH. Deploying stripped-down **`kube-prometheus-stack`** (Prometheus + cAdvisor + optional Scope `B` pilot Grafana, Alertmanager disabled, pinned to the control-plane or a dedicated monitoring VM so it never competes with workloads on the 16 GiB worker), empirically validating the effective sampling frequency, `K/F/S/B` resource boundaries, and monitoring overhead in a pilot before freezing measurement settings (accounting for kubelet's hardcoded 10–15 s cAdvisor housekeeping cycle over steady windows), automated clock-synchronization checks, and pre/post no-session baseline collection are **planned v2 setup additions** not yet wired into `deploy/`.

### 4.2 Evaluated Framework Configurations and Comparability Controls

All four active VM platforms are configured with a common per-sandbox workload budget (**2 vCPU**, **4 GiB memory**, and **2 GiB disk** where applicable) and strict placement controls verified before execution by `placement_preflight.py` and `capacity_preflight.py`:

- **Native Kubernetes Pod (`v1/Pod`):** Runs directly on Kubernetes `v1.36.2` in namespace `scenario-a` with `Guaranteed` QoS (`requests == limits` = 2 CPU / 4 GiB), pinned to the dedicated worker node via `nodeSelector`, and with kubelet readiness probes disabled by default so health checks do not generate hidden traffic during idle windows.
- **Kubernetes SIGs Agent Sandbox (`agents.x-k8s.io/v1beta1`):** Installed via `deploy/agent-sandbox/install.sh`, creating `Guaranteed` QoS `Sandbox` resources pinned to the worker node. *(v2 hardening note: the installer currently fetches the upstream `releases/latest` manifest and will be pinned to an explicit `v1.0.x` release tag prior to v2 runs.)*
- **OpenSandbox BatchSandbox (`opensandbox-group/OpenSandbox`, `release-1.3.0` / SDK `1.3.0`):** Deployed via `deploy/opensandbox/install-batch.sh` with two explicit comparability fixes discovered during live testing: (1) **capacity relief**, scaling `opensandbox-ingress-gateway` to 1 replica and lowering gateway/server memory requests to `512 MiB` (otherwise default ~12 GiB requests starved 4 GiB workloads on a 16 GiB worker); and (2) a **`BatchSandbox` template ConfigMap overlay** (`placement_preflight.py`) that strips the chart's default `operator: Exists` toleration and pins workloads to the worker node (preventing sandboxes from scheduling onto the control plane). Backing Pods remain `Burstable` solely due to the chart's `BestEffort` `execd-installer` init container, while the main sandbox container requests and limits are matched (`2 CPU / 4 GiB`).
- **Agent Substrate (`agent-substrate/substrate`, pinned commit `90c70ed9...` in v1 validation):** Built from source and deployed via our six-stage installer (`deploy/substrate/00..05`), which enables `PodCertificateRequest` and `ClusterTrustBundle` feature gates on Kubernetes `v1.36.2`, deploys local `registry:2`, Postgres, RustFS, and `atenet` (`agentgateway`), and provisions a single-replica gVisor `WorkerPool` pinned to the worker node via `spec.template.nodeSelector` (`2 CPU / 4 GiB` requests, `3 CPU / 6 GiB` limits — `Burstable` worker Pod).

### 4.3 Workload Provenance and Scoping Decisions

Three explicit methodological decisions govern our setup and must be disclosed for reproducibility:

1. **Public-Trajectory Workload Reconstruction (`not_digest_verified`):** Google's canonical SWE-perf Artifact Registry image (`us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf6...`) remained inaccessible due to IAM restrictions (HTTP 403). We therefore reconstructed the 15-step `django__django-11099` trace from the public SWE-bench Verified trajectory using upstream `gke-labs/sweperf` (`c30c0d6`) [17], layered a minimal `/status_api_shim.py` so `/status` returns strict per-job `exit_code` and `completed_step`, and froze a unified digest-pinned image (`ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d...`, trace SHA-256 `67e2693c...`, config hash `9d490e45...`). All artifacts explicitly record this provenance and never claim digest equivalence to the restricted upstream image.
2. **Four Matched VM Platforms (Pausing Bare-Metal OpenSandbox Fast):** Although OpenSandbox Fast Sandbox (Firecracker microVMs) was deployed and functionally validated on bare-metal Grid'5000 `paradoxe` nodes (`kadeploy3` Debian 13, Kubernetes `v1.31.13`, Cilium `1.16.6`, XFS reflink, OAR `4386453`, commit `55a10e0`, 2/2 PASS), pooling bare-metal microVM measurements with EnOSlib VM clusters (`v1.36.2`) would confound platform architecture with hardware and Kubernetes version differences. Following our 21 December scope decision, new Fast experiments are **paused**; primary work evaluates the four matched VM platforms, while preserving Fast's adapter and bare-metal evidence separately. Hosted SaaS sandboxes (e.g., E2B, Modal) remain out of scope because they do not expose matched hardware or cluster telemetry.
3. **Scenario A First, Gated Progression:** Formal repeated runs (`APPROVE_REPEATS`) remain locked until v2 instrumentation, workload-independent manifests, and a separately versioned four-platform validation gate are implemented and jointly approved.

### 4.4 Validation Matrix (Completed) versus Planned v2 Evaluation Matrix

| Dimension | Completed v1 Functional Validation (Historical Feasibility) | Planned v2 Formal Evaluation (Not Yet Executed) |
| --- | --- | --- |
| **Primary Platforms** | 4 matched VM platforms (OAR `4386406`, `44228aa`, worker `virtual-158-28-2`) + separate bare-metal Fast (`4386453`, `55a10e0`) | **4 matched VM platforms only** (Native Pod, SIGs Agent Sandbox, OpenSandbox BatchSandbox, Agent Substrate) |
| **Scenario & Modes** | Scenario A: `reference` (4 verifications) + `idle` (3×243 s gaps, 7 verifications) | Scenario A: `A0` (matched zero-gap control) + `A1` (243 s + policy-audited longer idle) + conditional `A2` (explicit suspend/resume) |
| **Workloads** | 1 trace (`django__django-11099`, 15 steps, 4 cycles) | `django__django-11099` + **2 additional real repository traces** via declarative Workload Manifest |
| **Telemetry & Scope** | Driver `events.jsonl` + worker SSH `cgroup v2` (heterogeneous Pod vs. WorkerPod boundaries) | Versioned v2 events + `kube-prometheus-stack` (`SYS = K + F + S`) + matched pre/post no-session baselines (+ optional Scope `B` pilot Grafana) |
| **Repetitions & Gate** | `n = 1` per cell (**8/8 VM PASS**, **2/2 BM PASS**, equivalence aggregate gate PASS; `APPROVE_REPEATS=0`) | Separately versioned **4-platform v2 gate** → authorized targeted pilots → formal independent repeats (`n ≥ 5`, subject to sign-off) |

*Table 2: Comparison of the completed v1 validation setup and the planned v2 experimental matrix.*

---

## 5. Evaluation Results

`[Draft here once v2 experiments are complete — for interim/10-week reporting, strictly separate Historical v1 Feasibility Evidence from Formal v2 Results:]`
- **5.1 End-to-End Feasibility Validation (v1 Historical Baseline, `n=1`):** `[8/8 VM PASS at 44228aa / OAR 4386406 + separate 2/2 bare-metal Fast PASS at 55a10e0 / OAR 4386453; mechanism observations only — no rankings]`
- **5.2 Scenario A — Formal v2 Lifecycle & Resource Results (`A0` vs. `A1`, Multi-Trace):** `[Pending v2 execution]`
- **5.3 Scenario A — Conditional Explicit Suspend/Resume (`A2`) & Longer-Idle Sensitivity:** `[Pending policy audit and v2 execution]`

---

## 6. Discussion

`[Draft here — parallel to KubeCrucible §6 thematic findings + Threats to Validity:]`
- **Key Architectural Trade-offs:**
  - `[Finding 1: Native idle policies vs. explicit suspension — why "idle" ≠ "suspended"]`
  - `[Finding 2: Where costs actually live (Pod-per-session cleanup vs. resident shared WorkerPool overhead & transport)]`
  - `[Finding 3: Management model alone does not determine performance — implementation and resource scope (K+F+S) matter]`
- **Threats to Validity:**
  - Internal validity (accounting boundaries, observer interference, cache/order effects, single-trace vs. multi-trace coverage, `n=1` feasibility vs. formal repeats).
  - External validity (controlled Grid'5000 VM testbed, pinned versions, replay determinism vs. live LLM inference, bare-metal vs. VM stratum split).
  - Construct validity (working-set estimation, synthetic idle/load parameters vs. production traces).

---

## 7. Related Work

Whereas Section 2 introduced the Kubernetes sandbox platforms evaluated in this study, this section positions our benchmark against the most directly relevant prior work across three themes: agent workload and sandbox systems, coding-agent and hosted sandbox benchmarks, and Kubernetes performance benchmarks.

### 7.1 Agent Workloads and Single-System Sandbox Studies

Empirical trace studies show why AI agent execution breaks conventional cloud assumptions. GitHub Copilot production traces document long cross-turn container idle gaps (243 s median; >90 min at P95) [2], AgentCgroup reveals sharp 1–2 s tool-level CPU/memory spikes under `cgroup v2` [3], and ARIES shows that tool and harness execution can account for up to ~48% of end-to-end agent latency while frequent snapshot-based suspension remains expensive [18]. On the infrastructure side, Sandman analyzes ~3.1M production RL sandbox creations on shared Kubernetes (distinguishing Pod readiness, `execd` readiness, and first-command latency) [1], DeltaBox optimizes millisecond-scale filesystem/process checkpointing [20], and SIGs Agent Sandbox's tuning documentation profiles warm-pool adoption, Pod `PATCH` writes, and `409` conflicts for a single controller [10]. Together, these works motivate our lifecycle metrics and Scenario A design, but each characterizes agent demand or optimizes a single runtime rather than comparing multiple Kubernetes sandbox architectures under matched infrastructure and a shared `K+F+S` resource scope.

### 7.2 Coding-Agent and Hosted Sandbox Benchmarks

Open-source sandbox benchmarks such as **Agent Sandbox Benchmark** (FrigaZzz) [21] and **ComputeSDK Benchmarks** [22] automate provider-neutral evaluations—measuring Time-to-Interactive (request-to-first-command), build/code tasks, burst reliability, and cost-per-build—but target commercial hosted providers (e.g., E2B, Modal, Daytona) whose underlying hardware, control planes, and internal resource consumption cannot be matched or inspected. In the software-engineering domain, **SWE-Gym** [15] introduces three-tier containerized task images paired with automated test harnesses, and **EvoCode-Bench** [16] adds cumulative multi-turn verification across evolving repository edits; however, both evaluate LLM accuracy on single-host Docker rather than Kubernetes lifecycle overhead. Closest on the replay side is **`gke-labs/sweperf`** [17], which replays recorded coding trajectories on Kubernetes without live LLMs in the loop, but relies on container exit codes and coarse node-level `kubectl top` samples (~10 s) rather than independent cumulative state verification or non-overlapping `K/F/S` resource attribution.

### 7.3 Kubernetes Performance Benchmarks

Standard Kubernetes benchmarks such as **ClusterLoader2** [23] and **kube-burner** [24] measure single-cluster API-server and Pod-provisioning scalability using synthetic, stateless workloads without stateful multi-turn verification or idle-policy semantics. Most closely aligned in methodology is **KubeCrucible** [5], which benchmarks competing Kubernetes multi-cluster federation frameworks using modular adapters, passive `LIST`/`WATCH` observation, Prometheus monitoring, explicit component scoping, and offline analysis. Our benchmark adapts KubeCrucible's evaluation discipline to single-cluster, stateful AI agent sandboxes—advancing the completion boundary from `Pod Ready` to independently verified commands and workspace state, and expanding component scope from federation management (`K+F`) to full session-serving cost (`SYS = K + F + S`) with matched no-session baselines.

### 7.4 Comparative Summary

Table 3 contrasts these directly related groups against our Scenario A benchmark. None combines a matched multi-framework Kubernetes comparison, deterministic real-trace coding replay, independent cumulative state verification, explicit separation of native idle from explicit suspension, and full-stack `K+F+S` resource accounting.

| Related Work | Multi-Framework K8s | Real Trace Replay | Independent State Verification | Idle vs. Suspend Policy | Full `K+F+S` Resource Scope |
| --- | :---: | :---: | :---: | :---: | :---: |
| **Copilot [2], AgentCgroup [3], ARIES [18]** | No | Trace / live | Task outcome only | Observed / modeled | Host / container only |
| **Sandman [1], DeltaBox [20], SIGs Tuning [10]** | No (single system) | Training / synthetic | System-specific / none | Single mechanism | Single system / controller |
| **FrigaZzz [21], ComputeSDK [22]** | Hosted SaaS only | Dev / build tasks | Client stdout / build checks | Limited / provider-specific | No (client-side + billing) |
| **SWE-Gym [15], EvoCode-Bench [16], `sweperf` [17]** | No (Docker / single K8s) | Yes (live / replay) | Yes (SWE-Gym/EvoCode); exit code (`sweperf`) | No | No (`kubectl top` in `sweperf`) |
| **ClusterLoader2 [23], kube-burner [24], KubeCrucible [5]** | KubeCrucible (federation) | Synthetic / arrivals | No (`Pod Ready` only) | No | `K+F` (KubeCrucible) |
| **This Work (Scenario A v2)** | **Yes (4 matched VM K8s)** | **Yes (pinned traces)** | **Yes (probe + cumulative checks)** | **Yes (`A0` / `A1` / cond. `A2`)** | **Yes (`SYS = K + F + S` + baseline)** |

*Table 3: Focused comparison of our benchmark against directly related agent-workload, sandbox-benchmark, and Kubernetes-benchmark studies.*

---

## 8. Conclusion & Future Work

`[Draft here — concise synthesis of benchmark contribution, validated architectural insights, and next steps (additional traces, Scenario B/C, fair bare-metal microVM comparison).]`

---

## References

`[Maintain consistent bibliography synchronized with ../../natalia.tex and ./existing_metrics_survey.md. Below are the references cited in Sections 2, 3, 4, and 7:]`

- **[1]** Y. Yan et al., *Sandman: Building and Operating Sandboxes for Agentic Reinforcement Learning on Shared Kubernetes*, arXiv:2610.39711 (2026). https://arxiv.org/abs/2610.39711
- **[2]** B. Liu, H. Qiu, I. Goiri, R. Fonseca, R. Bianchini, and E. Choukse, *Agentic Coding in the Wild: Characterizing GitHub Copilot Traces at Production Scale*, arXiv:2608.00101 (2026). https://arxiv.org/abs/2608.00101
- **[3]** Y. Zheng, J. Fan, Q. Fu, Y. Yang, W. Zhang, and A. Quinn, *AgentCgroup: Understanding and Controlling OS Resources of AI Agents*, arXiv:2602.09345 (2026). https://arxiv.org/abs/2602.09345
- **[4]** Kubernetes Authors, *Kubernetes Documentation: Architecture, Pods, and Custom Resources* (2026). https://kubernetes.io/docs/concepts/
- **[5]** Anonymous Author(s), *KubeCrucible: A Benchmark System for Kubernetes Multi-Cluster Federation Frameworks*, ICPE '27 manuscript (internal methodological reference).
- **[6]** Kubernetes Authors, *KEP-4317: Pod Certificates (`PodCertificateRequest`)* & *Kubernetes v1.37 Release Notes* (2026). https://kubernetes.io/docs/reference/access-authn-authz/certificate-signing-requests/
- **[7]** Kubernetes Authors, *KEP-3257: Cluster Trust Bundles (`ClusterTrustBundle`)* (2026). https://kubernetes.io/docs/reference/access-authn-authz/certificate-signing-requests/#cluster-trust-bundles
- **[8]** Kubernetes SIG Apps, *Agent Sandbox (`kubernetes-sigs/agent-sandbox`)*, GitHub repository (accessed Dec 2026). https://github.com/kubernetes-sigs/agent-sandbox
- **[9]** Kubernetes SIG Apps, *Agent Sandbox Releases (`v1.0.x`, `v1beta1` API graduation, PVC retention & UID routing)*, GitHub Releases (accessed Dec 2026). https://github.com/kubernetes-sigs/agent-sandbox/releases
- **[10]** Kubernetes SIG Apps, *Agent Sandbox Performance Tuning & Assessment Documentation* (2026). https://github.com/kubernetes-sigs/agent-sandbox/blob/main/docs/performance-tuning.md
- **[11]** OpenSandbox Group, *OpenSandbox (`opensandbox-group/OpenSandbox`, `1.3.x` release line & `BatchSandbox`)*, GitHub repository & releases (accessed Dec 2026). https://github.com/opensandbox-group/OpenSandbox
- **[12]** Agent Substrate Authors, *Agent Substrate (`agent-substrate/substrate`, `ate.dev/v1`)*, GitHub repository (accessed Dec 2026). https://github.com/agent-substrate/substrate
- **[13]** Agent Substrate Authors, *Agent Substrate Releases (`v1.0.x`–`v1.1.0`)*, GitHub Releases (accessed Dec 2026). https://github.com/agent-substrate/substrate/releases
- **[14]** OpenSandbox Group, *Fast Sandbox (`opensandbox-group/fast-sandbox`, `v1alpha2` Firecracker microVM runtime)*, GitHub repository (accessed Dec 2026). https://github.com/opensandbox-group/fast-sandbox
- **[15]** J. Pan, X. Wang, G. Neubig, N. Jaitly, H. Ji, A. Suhr, and Y. Zhang, *Training Software Engineering Agents and Verifiers with SWE-Gym*, ICML 2025 / arXiv:2412.21139. https://arxiv.org/abs/2412.21139
- **[16]** UniPat-AI, *EvoCode-Bench: Evaluating Coding Agents in Multi-Turn Iterative Interactions*, arXiv:2605.24110 (2026). https://arxiv.org/abs/2605.24110
- **[17]** GKE Labs, *SWE-perf Benchmark Replay Implementation (`gke-labs/sweperf`)*, GitHub repository (pinned commit `c30c0d6`, 2026). https://github.com/gke-labs/sweperf
- **[18]** J. Park et al., *Rethinking AI Cloud Infrastructure for Agentic Serving Systems with the Aries Experimentation Framework*, arXiv:2607.29069 (2026). https://arxiv.org/abs/2607.29069
- **[19]** J. Huang et al. (DeepSeek-AI), *DeepSeek Elastic Compute (DSec): A Sandbox Infrastructure for Effective Agentic Training at Scale*, arXiv:2609.22978 (2026). https://arxiv.org/abs/2609.22978
- **[20]** Y. Dong et al., *DeltaBox: Scaling Stateful AI Agents with Millisecond-Level Sandbox Checkpoint/Rollback*, arXiv:2605.22781 (2026). https://arxiv.org/abs/2605.22781
- **[21]** FrigaZzz, *AI Agent Sandbox Benchmark and Field Guide*, GitHub repository (accessed Dec 2026). https://github.com/FrigaZzz/agent-sandbox-benchmark
- **[22]** ComputeSDK, *ComputeSDK Benchmarks*, GitHub repository (accessed Dec 2026). https://github.com/computesdk/benchmarks
- **[23]** Kubernetes SIG Scalability, *ClusterLoader2: Kubernetes Scalability and Performance Testing Framework* (2026). https://github.com/kubernetes/perf-tests/tree/master/clusterloader2
- **[24]** S. S. Malleni et al., *Into the Fire: Delving into Kubernetes Performance and Scale with Kube-burner*, in Companion of ACM/SPEC ICPE (2024).
