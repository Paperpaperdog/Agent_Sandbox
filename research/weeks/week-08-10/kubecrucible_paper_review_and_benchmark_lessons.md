# KubeCrucible — paper review and methodological lessons for Agent Sandbox

**Reading date:** 16 December 2026  
**Context:** Recommended by Chih-Kai after the Weeks 6–7 progress review. Companion to [the three-week action plan](post_meeting_feedback_and_action_plan_2026-12-16.md).  
**Source:** *KubeCrucible: A Benchmark System for Kubernetes Multi-Cluster Federation Frameworks*, Anonymous Author(s), 11-page manuscript supplied as `KubeCrucible_Paper.pdf`. The manuscript uses ICPE '27 (Gothenburg, 2027) formatting. Authorship, publication/acceptance status and final bibliographic identifiers have not been independently established.  
**Source version:** SHA-256 `6fb435502b052833c000fd5710ef9385d53d3b7f5e039a6f5a643b5584554f9f`.  
**Evidence convention:** Section, figure, table and page references below refer to the supplied manuscript, with PDF pages numbered 1–11. The source PDF is not redistributed here. Part I summarizes the paper; Part II proposes adaptations for our project, not claims about the authors' implementation.

## Executive summary

KubeCrucible is a benchmark for comparing Kubernetes multi-cluster federation frameworks that implement different workload-management models. It addresses a methodological problem: previously reported performance figures are hard to compare because workloads, operations, completion criteria, environments and measurement methods differ. It separates common benchmark operations from framework-specific actions, observes actual resource states rather than trusting request acknowledgements, and defines three use-case-motivated scenarios with explicit measurement windows. Prometheus measures resource consumption; packet capture measures management-member traffic; offline analysis aggregates five repetitions.

**Why it matters to us:** the application domain differs from Agent Sandbox, but the experimental design is directly relevant. We can adopt its separation of scenario execution, adapters, independent state observation, monitoring and offline analysis; its explicit system-component inventory; and its discipline of explaining performance in terms of particular operations and scenarios. We must extend that approach with independently verified execution, persistent task state, suspend/resume eligibility, trace-specific verifiers and appropriate short-latency instrumentation.

# Part I — What the paper does

## 1. Motivation, background and research gap

### Motivation (Introduction, pp. 1–2)

Computing-continuum deployments distribute cloud and edge resources across many locations. A single Kubernetes cluster has practical scaling and deployment constraints; multiple independently managed clusters can be coordinated through a federation. The authors motivate performance evaluation because the amount of work, number of member clusters and changing request patterns can affect different management implementations differently.

Existing studies report useful results for individual frameworks, but their workload sizes, operations, environments, configuration settings and measurement methods differ. Version and configuration changes also make earlier performance results difficult to generalize.

### Background and taxonomy (Section 2, pp. 2–3; Figure 1)

A management cluster coordinates placement across member clusters, each of which keeps its own Kubernetes control plane. The paper classifies how workload specifications reach those member clusters.

| Management model | Mechanism | Structural trade-off |
| --- | --- | --- |
| Push | Management-side controllers send resource requests to selected member-cluster APIs. | Requires reachability from management to members; network access configuration may become complex. |
| Pull | Agents on members retrieve assigned workload specifications and apply them to local Kubernetes APIs. | Inbound access can be concentrated at management, but member agents introduce additional communication and resource costs. |
| Offloading | Remote compute is represented as virtual nodes visible to the management-cluster scheduler; assigned workload execution and status are synchronized with the provider. | Higher-level controllers can remain on the management side; management-plane dependence is not eliminated. |

| Evaluated framework | Tested model(s) | Paper's description |
| --- | --- | --- |
| Karmada | Push and Pull | Dedicated API server, controller manager and scheduler; direct requests or member agents depending on mode. |
| Open Cluster Management (OCM) | Pull | Hub/spoke management, with member work-agents applying and maintaining assigned workloads. |
| KubeFleet | Pull | Placement via ClusterResourcePlacement and member agents. |
| Liqo | Offloading | Consumer/provider cluster peering and virtual-node-based remote execution. |

Four frameworks produce **five evaluated configurations** because Karmada is tested in two modes. This distinction between an implementation and a configuration is important when reasoning about architecture versus performance.

### Existing work and gap (Sections 1 and 7, pp. 1–2, 10)

The related-work section distinguishes Kubernetes single-cluster performance and scalability benchmarks (including ClusterLoader2, kube-burner, COFFEE and K-Bench) from multi-cluster federation evaluations. It discusses KubeFed experiments involving two clusters, Karmada's 100-cluster report, KubeFleet's virtual-member-cluster evaluation, and system-specific evaluations such as mck8s, Liqo and UnBound.

The gap identified by the authors is not a lack of performance studies. It is the lack of a reusable, common evaluation system that compares federation frameworks across management models under consistent conditions. The paper asserts novelty with an explicit knowledge qualifier; this review does not independently establish that claim.

### Objective and contributions (Section 1, p. 2)

1. Build an extensible, modular benchmark system that supports Push, Pull and Offloading frameworks.
2. Provide common performance measurements and three scenarios motivated by real deployment patterns.
3. Demonstrate the benchmark on four frameworks/five configurations, at scales up to 10,000 workload Pods and 200 member clusters, including dynamic request profiles.

The paper's contribution is both a reusable benchmark method and an empirical demonstration. It is not a proof of a universal best federation architecture.

## 2. Benchmark system design: the most relevant part for our driver

**Source:** Section 3.1, pp. 3–4; Figure 2 and Listings 1–2; Section 3.4, p. 6, Figure 3.

The benchmark accepts a scenario, a federation framework and (where appropriate) a scale. Framework-native manifests and commands are handled internally.

| Module | Responsibility |
| --- | --- |
| Launcher | Reads a user configuration; prepares the benchmark environment and installs the chosen framework and required measurement components; hands configuration to the Scenario Executor. Kubernetes clusters must already exist. |
| Scenario Executor | Sequences common operations, enforces scenario-specific completion conditions or scheduled request timing, coordinates repetitions, measurement windows, result collection and test-data cleanup. |
| Adapter | Translates each common operation into the selected framework's native resources and calls. Handles framework-specific preparation and configuration. |
| Benchmark Agent | Observes Kubernetes resource state using LIST/WATCH; records identities, states and timestamps needed to decide whether operations have actually completed. |
| Monitoring Tools | Prometheus records node/container CPU and memory data; tcpdump captures management-member traffic. |
| Analyzer | Associates records with tests and measurement windows, categorizes components, derives metrics and aggregates results offline. |
| Federation Framework | The system under test, not part of the benchmark implementation itself. |

### Common operations

The paper standardizes four logical operations:

| Operation | Purpose |
| --- | --- |
| Form federation | Attach selected member clusters to a management cluster. |
| Create workload | Request deployment of target workload resources. |
| Delete workload | Request removal of those resources. |
| Detach federation | Remove members from the federation. |

Each framework maps those operations to its own APIs and resources. The logical operation is common; the internal number and sequence of calls need not be identical. The observer determines completion according to the benchmark scenario rather than just treating an accepted request as successful execution.

The user-facing YAML contains scenario/framework/scale. The internal adapter configuration identifies framework/version and mappings from the four common operations to native actions. This separation is what allows new frameworks to reuse scenario logic and observation rules.

### Execution workflow

Figure 3 defines a ten-stage workflow: configure, prepare, start measurements, execute scenario operations, invoke native operations, let the framework manage the federation, collect results, transfer them to the Analyzer, clean test data and analyze offline. Table 2 further specifies when each operation occurs in each scenario. This avoids conflating installation, scenario setup, the timed phase and teardown.

## 3. Performance metrics: definitions and measurement scopes

**Source:** Section 3.2, pp. 4–5; scenario-specific windows in Section 3.3, pp. 5–6; figures and units in Section 5, pp. 7–9.

The paper defines **three metric families**, not an unrestricted collection of performance numbers: operation time, resource consumption and network traffic. It uses observable endpoints and scenario-dependent measurement windows.

### 3.1 Operation time

Operation time is elapsed time between submitting a request and observing the expected state. Expressed mathematically from the paper's definition:

`L_op = t_observed_completion - t_request_submitted` (seconds).

| Operation | Completion condition | Observer / scenario |
| --- | --- | --- |
| Workload creation | All target Pods observed Ready. | Member-side Benchmark Agent, S1. |
| Workload deletion | All target Pods observed deleted. | Member-side Benchmark Agent, S1. |
| Federation formation | All selected member clusters observed Ready. | Management-side Benchmark Agent, S2. |
| Federation detachment | All selected members observed detached. | Management-side Benchmark Agent, S2. |

These are **batch completion times (makespans)**, not averages of individual Pod or cluster creation durations. Kubernetes Pod Ready is the condition selected by this benchmark; it is not an independent application/task correctness test.

The paper specifies that LIST/WATCH supplies state observations. Section 4 describes clock synchronization with Chrony and remaining correction below 10 ms before tests. An observation timestamp can differ from an internal transition timestamp, so observation and transport delay are part of the interpretation.

### 3.2 Resource consumption

Prometheus collects CPU and memory metrics. Crucially, the paper categorizes system Pods before summing resource usage.

| Category | Examples | Included in federation-system resource consumption? |
| --- | --- | --- |
| Framework-specific components | Pods belonging to the evaluated federation framework, including required agents. | Yes |
| Kubernetes infrastructure components | API server, controller manager, scheduler, etcd, CoreDNS, CNI and kube-proxy. | Yes |
| Monitoring Tools | Benchmark monitoring components. | No |
| Benchmark Agent | The independent benchmark observer. | No |

The reported federation-system resource usage sums the first two categories across management and member clusters. Application workload Pods are not part of the stated system-component sum; do not confuse federation-system consumption with the total resources used by all application workloads. Monitoring/observer overhead is excluded from that reported sum, not assumed physically absent.

Results are presented as average **CPU usage in cores** and **memory usage in GiB**, with time-series plots for selected scales. The resource summary window for S1 and S2 is the 300-second steady interval after the target resources become Ready. S3 uses the one-hour request-profile window.

**Important source limitation:** the manuscript does not specify exact Prometheus series names, label filters, the memory gauge semantic (e.g. usage versus working set/RSS), CPU rate window or exact sample-weighting/integration rule. It therefore motivates our own metric dictionary but does not provide a complete implementation-ready metric specification.

An explicit mathematical form for a time-averaged system resource metric, consistent with the paper's stated aggregate and window concept, is:

`R_system(t) = sum of R_c(t) over included non-overlapping components c`

`mean_R_system = (1 / (t1 - t0)) * integral_[t0,t1] R_system(t) dt`

This is **our formalization of the stated measurement idea**, not a formula or sampling algorithm quoted from the paper. Do not attribute a particular counter, working-set gauge or integration algorithm to KubeCrucible without inspecting the implementation.

### 3.3 Network traffic

The paper captures traffic at the management cluster using tcpdump and filters packets exchanged in either direction between management and member-cluster IP addresses. The average traffic rate is explicitly defined as:

`average_network_rate = total_matching_packet_bytes / measurement_window_seconds`.

Results are shown in MB/s. For S1 the window runs from workload creation start through deletion completion; S2 runs from formation start through detachment completion; S3 covers the one-hour profile. The time-series plots in Figures 6 and 9 show the steady-window behavior. The capture includes matching traffic that is not necessarily caused by the framework alone; the authors disclose that limitation.

### 3.4 Measurement-window crosswalk

| Scenario | Operation time | CPU/memory summary window | Network-rate summary window |
| --- | --- | --- | --- |
| S1 | Create and delete target Pod batch. | 300 s after all target Pods Ready. | Creation start to deletion complete. |
| S2 | Form and detach selected members. | 300 s after all selected members Ready. | Formation start to detachment complete. |
| S3 | Does not wait for readiness; no S1/S2-style makespan reported. | Each 3,600 s request profile. | Each 3,600 s request profile. |

This table is particularly important: CPU/memory and network results need not use the same interval. A number is meaningful only with its scope, window and scenario.

### 3.5 Repetitions and aggregation

Each benchmark test is repeated five times; results are reported with mean and sample standard deviation. In the results, error bars refer to variation across the five repetitions. Time-series plots reveal behavior obscured by summary averages. The manuscript does not establish that five runs give adequate statistical power for every metric or workload.

## 4. Built-in scenarios and workload design

**Source:** Section 3.3, pp. 5–6; Tables 1–2; evaluation matrix, Section 4, pp. 6–7.

The scenario structure links a real deployment motivation to a controlled variable and a small set of measurements.

| Scenario | Motivation | Variable / workload | Procedure and key observations |
| --- | --- | --- | --- |
| S1 — Workload scalability | Production clusters can host thousands of Pods. | 2,000–10,000 nginx Pods in steps of 2,000; one management and one member cluster. | Create target workload; wait for every target Pod Ready; measure steady 300 s; delete and wait for deletion. |
| S2 — Federation scalability | Production federations can contain hundreds of clusters. | 50, 100, 150, 200 pre-deployed member clusters; no application workloads. | Attach members; wait for all Ready; measure steady 300 s; detach and observe completion. |
| S3 — Workload request dynamics | Workloads arrive and terminate over time rather than as one batch. | Three one-hour request profiles derived from a processed sample of Google 2019 cluster traces; stress-ng Pods. | Replay scheduled creates/deletes without waiting for readiness; measure each one-hour window; clean leftovers and allow cooldown. |

S1 varies workload scale. S2 varies federation scale without application work. S3 varies request dynamics while retaining controlled test conditions. Their purpose is complementary; they do not represent three arbitrary combinations of the same benchmark.

### S3: how the trace is transformed

The source contains scheduling events and resource-usage observations, but these do not reliably recover complete task lifetimes. KubeCrucible retains scheduling-event timing for creation and uses **synthetic durations** for deletion.

The authors select one-hour windows from Days 1, 16 and 31. They examine 1,381 one-minute-spaced candidate windows per selected day, use both arrival count and observed usage activity, require minimum percentile/activity/coverage conditions, and select the best balance using the harmonic mean of percentile ranks. Observed usage activity is the average count of distinct tasks covered by usage records over 60 one-minute points; missing observations are counted as zero in the paper's selection procedure. Both measures must meet the day's 60th percentile, reach at least 20% and 15% of their respective daily maxima, and usage must be observed at at least 25% of sampling points.

| Profile (Table 1, p. 5) | Time window | Arrival count | Observed usage activity | Synthetic duration (s) |
| --- | --- | ---: | ---: | ---: |
| Day 1 | 20:20–21:20 | 168 | 150.82 | 264.58 |
| Day 16 | 17:35–18:35 | 282 | 22.80 | 188.43 |
| Day 31 | 22:10–23:10 | 819 | 17.25 | 210.65 |

Each arrival creates a stress-ng Pod. Normalized resource requests are scaled using fixed factors of 4 CPU cores and 8 GiB; deletion is scheduled after the profile's average duration derived from deduplicated usage intervals. These are controlled derived/synthetic workload choices, not direct observations of complete production lifetimes.

The federation is created once for the profiles; after each hour, remaining Pods are removed and there is a 600-second cooldown. The benchmark does not wait for Pod Ready before sending later planned requests. S3 therefore tests response to an offered request pattern; its reported resource/network results are not by themselves a verified successful throughput metric.

## 5. Experimental setup and reproducibility

**Source:** Section 4, pp. 6–7.

| Item | Reported configuration |
| --- | --- |
| Physical hosts | Two Intel Xeon Gold 5320 CPUs (52 cores total per server), 384 GiB memory, 25 Gbps Ethernet. |
| Execution environment | VMs on dedicated servers; Debian 13, Linux 6.12.73+deb13-amd64. |
| Kubernetes and networking | Kubernetes v1.36.2; Cilium v1.20.0. |
| Clock synchronization | Chrony; remaining clock correction below 10 ms before tests. |
| Monitoring | kube-prometheus-stack v87.21.0; 5 s scrape interval; tcpdump v4.99.5. |
| Framework versions | Karmada v1.18.0, OCM v1.3.1, KubeFleet v0.3.1, Liqo v1.2.0. |
| Management cluster (all scenarios) | CP VM 12 vCPU/48 GiB hosting Prometheus/tcpdump; worker VM 24 vCPU/96 GiB hosting management-side framework and tcpdump. |
| S1 member cluster | CP VM 12 vCPU/64 GiB; 100 worker VMs, 2 vCPU/6 GiB each. |
| S2 member clusters | 50–200 single-node clusters on 2 vCPU/6 GiB VMs; no workload Pods. |
| S3 member cluster | CP VM 12 vCPU/64 GiB; 12 worker VMs, 8 vCPU/48 GiB each. |

The topology is held constant across compared configurations **within each scenario**. Different scenarios have different testbed sizes, so their absolute resource totals should not be pooled as if the infrastructure were identical.

## 6. Main empirical results and their interpretation

**Source:** Section 5, pp. 7–9; Section 6, pp. 8–10; Figures 4–10. All numbers below are author-reported averages, not our re-measurements.

### S1 — workload scale

At 10,000 Pods (Figure 4), the paper reports:

| Configuration | Creation (s) | Deletion (s) |
| --- | ---: | ---: |
| OCM-Pull | 605 | 876 |
| KubeFleet-Pull | 715 | 2,087 |
| Liqo-Offloading | 877 | 3,247 |
| Karmada-Pull | 1,876 | 911 |
| Karmada-Push | 2,660 | 1,233 |

OCM has the shortest creation and deletion averages at this scale. KubeFleet creates relatively quickly but deletes much more slowly. Liqo deletion increases from 149 s at 2,000 Pods to 3,247 s at 10,000 Pods. These observations show why creation and deletion should be measured independently.

For federation-system resources (Figure 5), OCM records 3.28 CPU cores and 41.10 GiB at 10,000 Pods; Liqo records the highest CPU usage (10.34 cores), and Karmada-Pull the highest memory (82.18 GiB). OCM also records the lowest average network rate (2.83 MB/s). Figure 6 reveals that Liqo has more network bursts and memory fluctuations in the steady window. These plots complement aggregate statistics; they do not by themselves isolate a causal bottleneck.

### S2 — federation scale

At 200 member clusters (Figures 7–9):

- Karmada-Push forms the federation in 77 s, compared with KubeFleet at 126 s and Liqo at 664 s.
- Karmada-Pull has the shortest reported detachment time, 60 s; OCM takes 787 s.
- Karmada-Push records 16.67 CPU cores and 212.77 GiB (lowest reported average system CPU/memory at this scale); Liqo records 48.67 cores and 348.22 GiB (highest).
- Karmada-Pull has a much higher average management-member traffic rate, 13.36 MB/s, compared with Karmada-Push 0.85 MB/s, OCM 0.18 MB/s and KubeFleet 0.23 MB/s. The steady-window time series is around 15 MB/s for Karmada-Pull.

The authors discuss agent status reporting, communication paths and load placement as explanations. The findings demonstrate that moving control work to agents does not automatically remove resource/network costs.

### S3 — dynamic requests

Liqo records the highest average CPU, memory and traffic among the tested configurations for the three profiles (Figure 10). Its average CPU increases from 0.938 cores (Day 1) to 1.016 (Day 16) and 1.274 (Day 31); traffic increases from 0.075 to 0.092 to 0.305 MB/s. In the Day 31 profile, OCM records 0.905 cores and 8.24 GiB versus Liqo's 1.274 cores and 10.63 GiB.

Karmada-Push and Pull have different relative network behavior in S2 and S3. For Day 31, the reported average rate is 0.044 MB/s for Push and 0.035 MB/s for Pull, reversing the ordering observed at 200 members in S2.

### Overall findings

The authors draw three central conclusions:

1. Performance depends on the operation and metric; a strong creation result does not guarantee strong detachment or low resource usage.
2. Management model alone is insufficient to predict behavior. Both different modes of Karmada and the different Pull implementations have different profiles.
3. Dynamic request patterns reveal effects that steady-scale experiments do not necessarily capture.

These are conditional comparisons, not a single framework ranking.

## 7. Limitations and future work

### Limitations stated in the paper (Section 6, p. 10)

- Results depend on VM testbed, hardware/network conditions, software versions and configurations.
- Packet measurements include all matching management-member traffic, not exclusively federation framework traffic.
- S3 preserves trace-derived request timing but synthesizes durations; it is not a replay of complete production lifetimes.

Future work includes more scenarios, metrics and workload datasets, geographic-network emulation, and improved portability and reproducibility.

### Additional methodological cautions for our use (reviewer's observations)

- The reported resource scope is appropriate to **federation-system management**; it is not an off-the-shelf definition of full agent session cost.
- The manuscript does not expose all low-level counter names, query/aggregation rules, missing-data handling or resource membership details needed for exact metric reproduction. Inspect code and validate those choices before claiming equivalence.
- S1/S2 measure batch readiness/deletion; they do not establish independently verified application correctness, process-memory fidelity or failure-aware throughput. S3 is not a direct stateful-agent workload.
- Five repetitions and standard deviations are useful reporting practices, but do not guarantee sufficiently stable tail-latency estimates. Failure handling and precise statistical requirements should be specified for our study.
- Time-series differences and architectural descriptions generate plausible explanations; targeted diagnostics or controlled interventions are needed for strong causal claims.

# Part II — How to use this paper in our Agent Sandbox project

Everything below is a **proposed adaptation for review**, not a description of KubeCrucible's implementation or an approved change to our benchmark.

## 8. Align our research storyline with this example

| Paper's research logic | Corresponding Agent Sandbox research logic |
| --- | --- |
| Motivation: distributed resources require federation management; management costs depend on scale and dynamics. | Agent sessions alternate execution and inactivity, retain task state and may arrive in bursts; lifecycle management induces resource and latency costs beyond startup. |
| Background: management/member clusters and Push/Pull/Offloading models. | Logical sandbox/session, Pod-per-session, controller-mediated scheduling, actor/worker reuse, optional multi-instance workers; distinguish orchestration from isolation runtime and state contract. |
| Related work: individual reports and existing Kubernetes benchmarks. | Provisioning/warm pools, agent workloads, resource control, snapshot/restore, sandbox-provider benchmarks and reusable evaluation systems. |
| Gap: inconsistent workloads, operations and measurement across frameworks. | Need for a controlled, state-aware lifecycle comparison under consistent application semantics, with attributable client, management, runtime and resource costs. Verify this gap against primary agent-sandbox literature before claiming novelty. |
| Objective: reusable common federation benchmark and empirical characterization. | Build a reusable agent-sandbox lifecycle benchmark and characterize architecture/workload/policy trade-offs, not maximize one platform's rank. |
| Method: common operations, scenarios, observers, metrics and comparable infrastructure. | Common logical session contract, configurable workloads, independent verifiers, native adapters, event/telemetry collection, explicit metric dictionary and analysis. |

**Suggested central question for discussion:** How do Kubernetes-managed agent sandbox implementations handle stateful, intermittent and concurrent session lifecycles, and which execution and management mechanisms explain their latency, resource costs and reliability under comparable workload contracts?

Keep the team's candidate RQ1 (cost placement), RQ2 (load response) and RQ3 (idle/state) mapping under review. KubeCrucible is a methodological reference, not evidence that these exact agent-sandbox research questions are novel.

## 9. Adapt the benchmark architecture

| KubeCrucible component | Proposed Agent Sandbox counterpart | Current status / required refinement |
| --- | --- | --- |
| Launcher | Config-driven benchmark runner | Existing scripts/configs; specify workload, platform/configuration, scenario, scale, policy, repetitions and version pins. EnOSlib remains the infrastructure deployment layer. |
| Scenario Executor | Python ScenarioADriver | Existing driver; make segment list, task contract and verifier manifest-driven rather than fixed to django-11099. |
| Adapter | PlatformAdapter and native implementations | Existing adapters; document required semantics and optional operations, retain native transport differences and specify common observable completion. |
| Benchmark Agent | Independent lifecycle/state observer | Existing lifecycle observations; consider LIST/WATCH and resource identity tracking for Kubernetes events, plus actor/native lifecycle observations where needed. |
| Monitoring Tools | Shared telemetry collectors | Current cgroup probes; evaluate Prometheus/kubelet/cAdvisor and node metrics with a verified component inventory. |
| Analyzer | Metric extraction and reporting pipeline | Current metrics code and analysis; separate canonical event schema, validated formulas, phase windows, quality gates and statistics. |
| Additional correctness layer | Replay service and trace-specific verifier | Required for Agent Sandbox: state continuity and independently verified task results, which a generic Pod Ready observer cannot establish. |

Source anchors in our repository: [ScenarioADriver](../../../benchmark/scenarios/scenario_a.py), [PlatformAdapter](../../../benchmark/adapters/base.py), [resource metrics](../../../benchmark/metrics/resources.py), [historical measurement contract](../week-06-07/scenario_a_measurement_contract.md).

Recommended configuration model (illustrative, not implemented):

```yaml
scenario: coding-agent-continuation
platform: native_pod
workload: django-11099
policy: native_idle
idle_duration_seconds: 243
repetitions: 5
metric_contract_version: v2-draft
```

The stable metric definitions and observation schema should not change when the workload manifest selects another eligible trace. The per-trace manifest defines pinned environment, segments and assertions; adding an unverified raw trace is not automatically a valid benchmark run.

## 10. Define operation completion and separate diagnostic phases

The paper's strongest methodological example is request-to-observed-state timing. For us, a successful API response or a running Pod is insufficient for a verified session. Define a shared contract that applies across the selected systems.

| Candidate operation | Proposed observable endpoint | Distinction to preserve |
| --- | --- | --- |
| Acquire | Common fixed command/service probe completes successfully, under the agreed readiness contract. | API acceptance, scheduling, runtime readiness and independently verified first command are different milestones. |
| Execute | Requested segment returns successful terminal status and expected execution result. | Driver-observed completion versus replay-server execution time; independent task verification may be a separate endpoint. |
| Verify | Required declared assertions have been evaluated and passed. | Infrastructure/transport error versus actual state failure. |
| Native idle / return | A declared return request is issued; previous state is re-verified, then a new command may execute. | Idle duration, verified continuation and time to first verified new command are distinct. |
| Explicit suspend / resume | A supported and observed state transition, followed by verified retained state on return. | Do not equate termination, recreation, freeze, filesystem restore and process-memory restore. |
| Release | Logical identity becomes inaccessible; separately confirm the specified physical resource release. | Delete acknowledgement, logical deletion, termination and reclaim confirmation are different events. |

A possible common elapsed-time formula is `L = t_end - t_start` with both client-side endpoints on the same monotonic clock. For server execution, calculate its duration within the server's own clock domain. Do not subtract absolute monotonic times from different machines. Failed or unsupported operations must not be assigned invented successful latencies.

KubeCrucible's state observation motivates explicit lifecycle events, but our sub-second operations require care with observer/poll cadence, transport setup and measurement overhead. A five-second monitoring scrape cannot resolve sub-second execution phases.

## 11. Resource metric redesign — directly addresses the supervisor's feedback

### 11.1 Define the component inventory first

Borrow the paper's separation of management components, Kubernetes infrastructure and measurement overhead, adapting it to our **agent-session** study.

| Proposed category | Example | Intended treatment |
| --- | --- | --- |
| Kubernetes common infrastructure | API server, scheduler, controller manager, etcd, relevant networking/node services. | Report consistently; measure common baseline and include in declared system total where appropriate. |
| Framework-specific management/runtime | Controllers, gateways, actor-worker services, pool services and other required runtime components. | Include in framework/platform cost with a documented inventory. |
| Workload execution / retained session state | Workload Pod or actor/runtime processes and session-associated resources. | Include when estimating total session-serving system cost; expose diagnostic subsets only when non-overlapping and attributable. |
| Benchmark instrumentation | External driver, observers, Prometheus and other collection components. | Account separately and avoid mixing into platform cost; assess real interference. |

The inclusion of the workload/session execution category is our adaptation, not a claim that the paper included application Pods in its federation-system metric.

The current validation measures NP/AS/Batch Pod cgroups, the Substrate Worker Pod, and a Fast Firecracker process. A change of units does not make these scopes equivalent. Build a verified mapping of process/container/Pod/cgroup identities and management components, with no parent/child double counting. Keep platform-wide totals, component diagnostics and baseline-adjusted increments distinct. Do not infer per-actor cost from an entire shared Worker Pod.

### 11.2 Candidate primary reporting units and formulas

KubeCrucible reports CPU in cores and memory in GiB, rather than only cumulative resource-time units. This supports using familiar units in our main plots. The following explicit formulas and possible counters are proposed for our v2 contract; they are **not exact Prometheus queries or formulas provided by the paper**.

| Metric | Proposed calculation | Unit / candidate source |
| --- | --- | --- |
| Average CPU usage | Sum compatible cumulative CPU-time increments over the declared component set, divided by valid observation duration. | Cores; multiply by 1,000 for mCPU. Candidate source: cAdvisor CPU-time counter; cross-check node/cgroup counters. |
| Average memory working set | Time-weighted mean of a consistently defined working-set gauge over the declared components and window. | MiB/GiB; candidate working-set gauge from kubelet/cAdvisor, validated for our versions. |
| Sampled peak working set | Maximum observed aggregate working-set sample in the declared window. | MiB/GiB; sampling resolution must be stated. |
| CPU time (auxiliary) | Sum compatible cumulative CPU-time increments. | CPU-seconds. |
| Memory occupancy integral (auxiliary) | Integrate a named memory gauge over time (e.g. trapezoids over valid sample intervals); do not conflate distinct gauges. | MiB·s or GiB·s. |
| Platform incremental usage | Matched one-session platform measurement minus matched no-session baseline, using the same scope/window definition. | Same resource units; report both raw measurements, variation and negative noisy estimates. |
| Network rate (optional diagnostic) | Bytes exchanged across a defined interface/endpoint set divided by window duration. | Bytes/s or MB/s, declare conversion, direction and double-counting rules. |

For a common valid duration T and a compatible cumulative CPU counter C measured in CPU-seconds:

`mean_CPU_cores = delta_C / T`

For a named memory gauge M in bytes and compatible timestamped samples (M_i, t_i):

`mean_memory_MiB = sum_i [0.5 * (M_i + M_(i+1)) * (t_(i+1) - t_i)] / (2^20 * T_valid)`

`sampled_peak_memory_MiB = max_i(M_i) / 2^20`

For discontinuous component lifetimes, define identity, membership, valid interval coverage, resets and treatment of absent resources explicitly. Aggregate non-overlapping components at consistent times; do not normalize incomparable windows or silently zero-fill missing telemetry. Requested/limited capacity is a separate quantity from observed usage.

The exact metric series, endpoint, query, aggregation, scrape/rate windows and extraction tests are still required. Historical `memory.current` integrals cannot be relabeled as memory working set.

### 11.3 Use phase-specific windows

| Window | Proposed purpose |
| --- | --- |
| Stable no-session baseline | Measure platform/common-cluster background costs under matched preparation and monitoring conditions. |
| Active replay segment | Measure execution-related resource consumption and peak behavior. |
| Native idle interval | Measure retained session cost without sending workload requests. |
| Confirmed suspended interval | Measure cost after actual suspension, excluding or separately reporting transition costs. |
| Return/restore and verification | Attribute wake/transport/verification cost. |
| Release and post-cleanup | Measure termination and reclamation behavior; verify expected baseline/retention. |
| Complete session | Quantify end-to-end resource cost per verified task, including failures as specified. |

For short phases, high-resolution event timing or validated counters may be needed. The paper's steady 300 s average is a useful methodological precedent, not a reason to impose its interval on every agent operation.

### 11.4 Diagnose before interpreting

Use independent telemetry and explicit component membership to check the unusually low historical Pod memory and CPU observations. Decompose the approximately 31–32 s NP/AS cleanup, Substrate proxy/health cost, and (if Fast remains in scope) cache/template/acquire variability. Use raw time series alongside summaries; do not force a performance difference or claim a root cause simply because a pattern appears in a graph.

## 12. Scenario and workload lessons

KubeCrucible varies one meaningful family of workload conditions at a time, then adds a dynamic profile. Our equivalent principle is to map each scenario to a research question and predeclared variables.

| Proposed project direction | Transferable lesson |
| --- | --- |
| Scenario A — intermittent coding-agent continuation | Compare a matched zero-gap control, native idle and eligible explicit suspend/resume separately. Vary traces and idle duration in bounded pilots; verify task state before further execution. |
| Scenario B — parallel evaluation/churn | Vary offered concurrency/rate and report verified successful throughput, completion latency, failures, resource and management costs. Consider planned arrivals independent of completion, as in S3, while retaining our own deadlines/correctness outcomes. |
| Optional Scenario C — persistent user agents | Compare logical population versus verified execution capacity and return patterns; test identity/state correctness, resource occupation and return latency. Confirm scope before implementing. |

Do not copy the paper's Pod scales, cluster counts, stress-ng requests, one-hour profiles or 300-second interval without a research rationale. Agent execution traces and arrival traces describe different things. Select replayable tasks based on predeclared characteristics and provenance, and distinguish observed data from synthetic segmentation/idle parameters.

The four-platform scope versus five-platform/Fast decision remains open. KubeCrucible compares configurations under matched scenario-specific testbeds; it does not demonstrate that our bare-metal Fast and VM-based platforms are directly comparable. Preserve Fast's historical validation and assess architecture coverage if excluding it from the primary study.

## 13. Statistical and reproducibility lessons

- Define a complete experiment cell by platform/configuration, workload, scenario, policy, scale/duration, cache/preparation condition and metric-contract version.
- Treat sessions (or independently repeated load runs) as repetition units. Multiple idle windows in one session are correlated.
- Record every offered attempt, success, failure, timeout and incomplete outcome. Explicitly define denominator and censoring rules. Do not invent completion latency for failures or use unsupported operations as zeros.
- Report the full small-cell sample, count, median/range, mean/SD where useful, and variability across independent repetitions; set replication and tail-percentile requirements before formal analysis. Five repeats are a precedent for pilot design, not proof of adequate power.
- Use aggregate plots across varying workload conditions and representative phase-aligned time series. Only compare matching scope, units, clock/endpoint semantics and conditions.
- Archive versions, resource manifests, workload/trace hashes, event records, raw metrics, query/extraction code, missing-data flags and verification results. Validate known synthetic loads and expected values before running the formal benchmark.

## 14. Concrete outputs to prepare before our next meeting

| Priority | Deliverable | How this paper informs it |
| --- | --- | --- |
| P0 | Research narrative + related-work gap matrix | Adopt the paper's motivation → taxonomy → comparative gap → benchmark contributions structure; substantiate with agent-specific evidence. |
| P0 | Common operation and adapter contract | Specify logical request, observable completion, native action mapping, independent verifier and optional capabilities. |
| P0 | Measurement Contract v2 + metric dictionary | Define all metric IDs, mathematical formulas, units, windows, component scope, exact sources, failure/validity rules and aggregation. |
| P0 | Resource scope diagram and component inventory | Show framework, Kubernetes infrastructure, session runtime and monitoring overhead separately; define matched totals and baselines. |
| P0 | RQ–scenario–metric matrix | Every primary outcome answers a question; each experiment changes a declared variable and has a reference/control. |
| P1 | Config-driven workload/driver schema and offline analyzer | Preserve common operations and measurements when selecting a new independently verified trace. |
| P1 | Monitoring and instrumentation validation plan | Validate candidate Prometheus/cgroup signals, timing, counter/gauge semantics, coverage and overhead. |
| P1 | Anomaly and idle-policy pilot plan | Target identified anomalies and native/explicit state transitions before expanding formal repetitions. |

The supervisor's request is to settle the scientific and measurement foundations before expanding the benchmark. This reading note is a methodological input to those deliverables, not a substitute for the full v2 specification.

## 15. Questions for joint review

1. What should the benchmark's unit be for each scenario: one verified logical session, one trial, one return or a fixed load window?
2. Which common operation-completion contracts and primary outcomes are meaningful across the chosen systems?
3. Which management, worker, workload and common-cluster components count in each resource measurement? What baselines and diagnostic subsets are necessary?
4. Which resource gauges and precise queries can be validated on the pinned Grid'5000 setup?
5. How do we keep execution traces, policy controls and verifier semantics configuration-driven without losing reproducibility?
6. Which metrics are necessary for the RQs, and which should be diagnostics only?
7. How do we preserve architecture coverage while avoiding incompatible environment and state-mechanism comparisons?

**Takeaway:** define the benchmark's common operation semantics, measurement windows, resource scope and correctness contract first. Once they are validated, scenarios and eligible workloads become configurable inputs; new traces should not require new metric definitions. KubeCrucible offers a strong design example, but the agent-specific state and measurement semantics still need to be specified and tested by us.

## Reading status and source pointers

- Primary source: user-supplied anonymous manuscript; relevant material: §1–2 (motivation/taxonomy), §3.1–3.4 (benchmark design, metrics, scenarios and workflow), §4 (setup), §5–6 (results and limitations), §7–8 (related work and conclusion).
- The manuscript lists an anonymous source-code repository in §3 (p. 3): `https://anonymous.4open.science/r/KubeCrucible-Anon-4E2D/`. It was not accessed for this reading note. No implementation-level claim beyond the manuscript has been verified.
- Our [post-meeting action plan](post_meeting_feedback_and_action_plan_2026-12-16.md), especially §§3.1–3.5 and 3.7, identifies the work to which these lessons apply.
- No paper PDF, experiment configuration, code, frozen result, validation gate or authorization was changed by adding this note. All proposed adaptations remain pending joint review.
