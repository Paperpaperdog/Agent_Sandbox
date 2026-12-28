# KubeCrucible — methodological reference

**Source:** *KubeCrucible: A Benchmark System for Kubernetes Multi-Cluster Federation Frameworks*, anonymous 11-page manuscript, ICPE '27 format. [Supplied paper](https://github.com/Paperpaperdog/Agent_Sandbox_Proposal/blob/7f3a747028af6f54a8550f0836845568cdae734a/ref/KubeCrucible_Paper.pdf). Publication status and implementation have not been independently verified.

## Research question and contribution

Kubernetes federations coordinate workloads across independently managed clusters. Existing framework evaluations differ in workloads, operations, testbeds and measurement methods, making comparisons difficult. KubeCrucible addresses this gap with a reusable benchmark, common operations and controlled scenarios (§1–2).

The study compares four frameworks in five configurations: Karmada (Push/Pull), OCM and KubeFleet (Pull), and Liqo (Offloading). Its contribution is a common evaluation method and empirical characterization, not a universal ranking.

## Benchmark design and metrics

Section 3.1 and Figure 2 define six modules: Launcher (configuration/preparation), Scenario Executor (operations/windows/repetitions), Adapter (native calls), Benchmark Agent (LIST/WATCH state observation), Monitoring Tools (Prometheus/tcpdump) and Analyzer (offline statistics). The four common operations are form federation, create workload, delete workload and detach federation. Framework-specific APIs are hidden behind adapters.

| Metric (§3.2) | Definition |
| --- | --- |
| Operation time (s) | Observed completion time minus request time. Creation ends when all target Pods are Ready; deletion ends when all are observed deleted. Formation/detachment use equivalent member-cluster conditions. |
| CPU and memory | Average usage in cores and GiB across framework-specific and Kubernetes infrastructure components. Benchmark agents and monitoring tools are excluded from the reported system cost; application workload Pods are outside that stated component sum. |
| Network rate (MB/s) | Matching management/member packet bytes divided by measurement duration. |

The paper defines resource scope and measurement windows but does not specify exact Prometheus series, memory gauge semantics or all aggregation rules. Five repetitions are summarized using mean and standard deviation. Chrony synchronizes clocks; Prometheus uses a 5 s scrape interval (§4).

## Scenarios and results

| Scenario (§3.3) | Controlled experiment | Measurement windows |
| --- | --- | --- |
| S1: workload scalability | Create/delete 2,000–10,000 nginx Pods. | CPU/memory: 300 s after all Ready. Network: creation through deletion. |
| S2: federation scalability | Attach/detach 50–200 clusters without application workloads. | CPU/memory: 300 s after all members Ready. Network: formation through detachment. |
| S3: request dynamics | Three one-hour Google trace-derived arrival profiles with synthetic durations. | CPU/memory/network: each 3,600 s profile; no wait for Pod readiness. |

At 10,000 Pods, OCM has the shortest reported creation/deletion times (605/876 s). At 200 member clusters, Karmada-Push forms the federation in 77 s and Karmada-Pull detaches in 60 s. Results vary across operations, scenarios and implementations even within the same management model (Figures 4–10). Time series help explain differences beyond averages.

Limitations: controlled VM testbed and pinned versions; network measurements include other matching traffic; S3 is not a full production-lifetime replay. The paper does not verify agent task or process-memory state.

## Lessons for Agent Sandbox

- **Research narrative:** follow KubeCrucible's actual paper structure — §1 Introduction (motivation, gap, benchmark objective & contributions) → §2 Background (domain concepts, management-model taxonomy, evaluated frameworks) → §3 Benchmark System (architecture, metrics, scenarios, workflow) → §4 Evaluation Setup → §5 Results → §6 Discussion & Threats to Validity → §7 Related Work → §8 Conclusion. Establish our agent-specific gap from relevant literature (see [`paper_draft.md`](./paper_draft.md)).
- **Driver:** separate launcher, scenario executor, native adapters, independent observer, monitoring and offline analyzer. Add our replay service and task/state verifier; Pod Ready alone is insufficient.
- **Metrics:** define observable completion, formula, unit, window, component membership and exact telemetry for each metric. Measure execution, communication and verification separately where needed.
- **Resource scope:** classify Kubernetes infrastructure, framework services, session runtime and measurement overhead. Compare consistent totals and matched no-session baselines; diagnose component costs separately. Prefer CPU cores/mCPU and a validated memory working-set gauge in MiB. Retain resource-time integrals as auxiliary quantities.
- **Scenarios:** vary meaningful workload conditions; keep native idle and actual suspend/resume distinct. Disclose synthetic parameters. Validate workload and measurement semantics before scaling.
- **Reproducibility:** pin environment and versions, retain raw observations, report all outcomes and independent repetitions. A 5 s scrape cannot resolve sub-second execution phases.

**Priority:** use §3.1–3.3 to prepare the common operation contract, Measurement Contract v2 and resource-scope diagram. These are methodological lessons, not approved implementation choices.

[Earlier detailed reading note](https://github.com/Paperpaperdog/Agent_Sandbox/blob/bd53a210c7b02c8f621094f6ce195870482c65be/research/weeks/week-08-10/kubecrucible_paper_review_and_benchmark_lessons.md).
