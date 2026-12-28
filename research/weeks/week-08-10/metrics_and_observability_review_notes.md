# Metrics & Observability Review Notes (Joint Discussion — 28 December 2026)

**Purpose:** Independent technical review of our current v1 metric code (`benchmark/metrics/`) and the v2 specification draft ([`measurement_contract_v2.md`](./measurement_contract_v2.md)) for joint discussion between Natalia, Bingrui, and Chih-Kai.  
**Boundary:** This note does **not** alter `measurement_contract_v2.md` or historical v1 evidence; it records verified technical constraints and concrete proposals before v2 implementation begins.

---

## 1. Current Implementation Reality vs. v2 Specification

- **Implemented today (v1 code):** Monotonic JSONL event logging (`benchmark/metrics/recorder.py`), worker-node SSH polling of raw `cgroup v2` (`cpu.stat:usage_usec` and `memory.current`) during idle windows (`cgroup_sample.py`), and trapezoidal integration (`resources.py`). **Zero** Prometheus, cAdvisor, Grafana, API-server counters, or v2 metrics exist in code yet.
- **Drafted in `measurement_contract_v2.md`:** 38 metric IDs (`LC01–11`, `RC01–11`, `CP01–04`, `SC01–06`, `QR01–06`) with strong methodological rigor (`SYS = K + F + S`, matched pre/post no-session baselines, `mCPU` & working-set `MiB`, First Verified Command, Logical Delete vs. Physical Reclaim, `<100` small-sample gate).

---

## 2. Technical Critique & Four Changes Recommended Before Implementation

### 2.1 Hardcoded Kubelet cAdvisor Refresh Wall (`10–15 s`) vs. Proposed `h = 1 s`
- **Issue:** `measurement_contract_v2.md` §10 proposes targeting `h = 1 s` effective cadence from kubelet/cAdvisor via Prometheus (with clock alignment `<= h/10`).
- **Verified Kubernetes constraint:** In upstream Kubernetes (`pkg/kubelet/cadvisor/cadvisor_linux.go`), kubelet's embedded cAdvisor housekeeping interval is **hardcoded** (`defaultHousekeepingInterval = 10s`, `maxHousekeepingInterval = 15s`) and **not configurable** via CLI flags or `KubeletConfiguration`.
- **Consequence:** Scraping kubelet `/metrics/cadvisor` every `1 s` only ingests 10–15 duplicated stale snapshots while inflating Prometheus TSDB load ~15×. This is why KubeCrucible scraped at `5 s` and measured steady **300 s** windows rather than 1–3 s active bursts.
- **Recommendation:**
  1. Target **5 s or 10 s Prometheus scrape intervals** for **steady windows** (no-session baselines, 243 s+ idle windows, and full-session windows).
  2. Do **not** rely on kubelet/cAdvisor for 1–3 s active replay segments; either omit per-segment short-phase resource metrics or use direct host `cgroup v2` boundary reads strictly as a diagnostic.

### 2.2 Scope & Complexity: Propose a ~10-Metric Scenario A Core Set
- **Issue:** 38 metric IDs (including 11 latency IDs, 11 resource IDs, custom interpolation grids, and Scenario B load metrics) is far heavier than comparable ICPE systems papers (e.g., KubeCrucible reports **3 core metrics**) and risks delaying v2 validation and drowning the paper/presentation.
- **Recommendation:** Keep `measurement_contract_v2.md` as the formal reference contract if desired, but **freeze a compact ~10-metric core set** for our Scenario A implementation and main paper tables:

| Family | Proposed Core Set (~10 Metrics) | Role |
| --- | --- | --- |
| **Lifecycle Latency** (driver monotonic clock, ms) | `LC02` (First Verified Command), `LC05` (Verified Segment), `LC06` (Verified Continuation after idle), `LC10` & `LC11` (Logical Delete & Physical Reclaim) *(+ `LC08`/`LC09` only when running explicit `A2`)* | Primary RQ1 / RQ3 |
| **Resource Cost** (`kube-prometheus-stack`, steady windows) | `RC01` (Avg CPU `mCPU`), `RC02` (Avg Working Set `MiB`), `RC03` (Peak Working Set `MiB`) reported for `SYS = K + F + S`, `K/F/S` breakdown, and baseline delta (`RC06`/`RC07`); log `container_memory_rss` as diagnostic pair | Primary RQ1 / RQ3 |
| **Control Plane** (Prometheus `kube-apiserver`) | `CP01` (API write-class requests) and `CP03` (`K+F` management CPU) | Primary RQ1 |
| **Reliability** (all offered units) | `QR01` (Verified Success %), `QR04` (State Preservation %), `QR05` (Cleanup Pass %) | Mandatory validity |

### 2.3 Adopting Standard `kube-prometheus-stack` + Grafana (Answering Supervisor Feedback)
- **Context:** During the Dec 15 review, our professor questioned why metrics looked ad-hoc and asked why we weren't using standard tooling like **Grafana**. Until now, Grafana was not mentioned in the repository.
- **Resource-footprint trap:** Our current EnOSlib cluster has only **1 CP VM (8 vCPU / 16 GiB) + 1 Worker VM (8 vCPU / 16 GiB)**, where OpenSandbox's default memory requests already caused worker scheduling failures on Dec 14. Full `kube-prometheus-stack` (Prometheus TSDB + Operator + Alertmanager + Grafana + `kube-state-metrics` + `node-exporter`) consumes ~1.5–3 GiB RAM and CPU spikes during compaction.
- **Recommendation (Best Practice):**
  1. **Deploy stripped-down `kube-prometheus-stack`** (Prometheus + cAdvisor + **Grafana** + `node-exporter`, minimal `kube-state-metrics`, **Alertmanager disabled**, 24 h retention).
  2. **Isolate monitoring off the worker VM:** Pin Prometheus and Grafana strictly to the **control-plane VM** or, preferably, a **dedicated 3rd monitoring VM** on the `paradoxe` host (~384 GiB physical RAM available), mirroring KubeCrucible's separation of monitoring onto its management cluster. Only lightweight `node-exporter` runs on the worker.
  3. **Clear division of roles:**
     - **Grafana (Scope `B`, excluded from `SYS`):** Use actively during pilots, debugging, and demos to visually sanity-check `K/F/S` usage, baseline drift, `working_set` vs. `rss`, and anomalies (such as the low v1 NP/AS memory).
     - **Prometheus HTTP API + Thin Offline Analyzer:** Export raw time series after each run and combine with `events.jsonl` offline for exact window averages, paired baselines, and reproducible tables/figures (avoiding PromQL `rate()`/`increase()` boundary extrapolation and keeping verified agent lifecycle timings on the driver clock).
  4. **Tools to skip for now:** Skip Loki, Tempo, full OpenTelemetry Collector pipelines, eBPF profilers (Pixie/Kepler/Parca), and `kube-burner`/`k6` for Scenario A to avoid unnecessary overhead and scope creep. *(Note: SIGs Agent Sandbox exposes native Prometheus `/metrics`, and OpenSandbox / Agent Substrate emit OTLP metrics—these can be noted as platform-specific diagnostics later, not primary cross-platform metrics.)*

### 2.4 Cgroup v2 Working-Set, gVisor Accounting, and Code Portability Nuances
- **`container_memory_working_set_bytes` (`memory.current - inactive_file`) pitfalls:** Heavy file I/O (`git`, `pytest`) populates `active_file` page cache, which is *not* subtracted from working set—causing apparent memory spikes even when heap is flat. **Fix:** Always record `container_memory_rss` (`anon`) alongside `container_memory_working_set_bytes` as a diagnostic pair.
- **gVisor (`runsc`) in Agent Substrate:** Guest heap is backed by `memfd` and freed lazily, plus the Go Sentry adds baseline memory overhead. cAdvisor accurately captures total host cgroup pressure at the WorkerPool Pod boundary (which is the right `S` charge for `SYS`), but cannot introspect inside gVisor without `runsc usage`.
- **Existing `cgroup_sample.py` limitation:** Current SSH sampling hardcodes `cgroupfs` paths (`/sys/fs/cgroup/kubepods/pod<UID>`), which breaks on `systemd` cgroup drivers; migrating primary resource collection to `kube-prometheus-stack` / cAdvisor resolves this natively.

---

## 3. Cross-Platform Comparability Audit ("When & How We Measure")

Inspecting `benchmark/scenarios/scenario_a.py` alongside all four VM adapters (`native_pod.py`, `agent_sandbox.py`, `opensandbox_batch.py`, `substrate.py`) reveals **six concrete measurement asymmetries** in v1 that directly caused several historical latency differences:

### 3.1 What Each Adapter *Actually* Timed in v1 (Apples-to-Oranges)

| Measured Phase | Native Pod (`native_pod.py`) | SIGs Agent Sandbox (`agent_sandbox.py`) | OpenSandbox Batch (`opensandbox_batch.py`) | Agent Substrate (`substrate.py`) | Why This Breaks Comparability |
| --- | --- | --- | --- | --- | --- |
| **`acquire`** | `create namespace` + `apply Pod` + poll `Running` (**2.0 s** sleep) + `port-forward` (**0.5 s** retry sleep) + `/health` **twice** + `kubectl version` | `apply Sandbox` + poll `Ready=True` (**0.5 s** sleep) + placement check. **NO `/health`, NO command, NO version query.** | `SandboxSync.create` (polls `execd` **0.5 s**, NOT replay `/health`) + `_capture_batch_resources` + `kubectl get deploy` versions | `_ensure_pool_and_template` (setup inside timer!) + `create actor` + `resume actor` + poll `RUNNING` (**2.0 s** sleep) + `proxy` (**hardcoded `time.sleep(2)`!**) + `/health` + `kubectl version` | Different end conditions (CRD Ready vs. `execd` vs. `/health`), **4× different poll intervals** (0.5 s vs. 2.0 s), hardcoded sleeps (`0.5 s` / `2.0 s`), and one-time setup/metadata calls mixed inside the timer! |
| **`common_first_exec`** | `acquired_at` → `sha256sum` (`kubectl exec`) + SSH cgroup sample + `kubectl get pod` + Cycle 1 replay | Same instrumentation via `kubectl exec` + Cycle 1 | Same instrumentation via SDK `commands.run` + Cycle 1 | Same instrumentation via SSH `runsc exec` + `kubectl-ate get` + Cycle 1 | **Benchmark instrumentation (`sha256sum`, SSH cgroup read, lifecycle inspect) is inside the latency timer!** |
| **`post_idle_return`** | Kill `port-forward` → restart `port-forward` (**0.5 s** retry sleep, **0.508 s** observed) + `/health` + `kubectl exec` verify | **No `pause_transport`/`ensure_transport`** (stateless `kubectl exec` → **0 s** transport) + verify (**0.412 s** total) | Close SDK → `SandboxSync.connect` + `/health` (**0.231 s**) + SDK verify | Kill `proxy` → restart `proxy` (**hardcoded `time.sleep(2)`**, **2.046 s** observed!) + `/health` + SSH `runsc exec` verify | Almost the entire gap (`0.412 s` AS vs. `2.996 s` Substrate) came from **adapter plumbing & hardcoded sleeps**, NOT sandbox idle wake-up! |
| **`cleanup`** | `delete pod` → waits **30 s default `terminationGracePeriodSeconds`** because PID 1 (`python3 /status_api_shim.py`) lacks a `SIGTERM` handler → **~31.9 s** | Same PID-1 **30 s grace period** → **~31.5 s** | `SandboxSync.destroy` + CR/Pod gone + cgroup absent → **~1.3–2.3 s** | `kubectl-ate delete actor` kills gVisor actor immediately (**~0.39 s**); underlying `WorkerPool` Pod is **never deleted** | Measures **PID-1 `SIGTERM` handling + Pod grace-period defaults** vs. keeping a standing WorkerPod alive, not pure deletion speed! |
| **Warm vs. Cold State** | Cold Pod every run | Cold Sandbox every run (WarmPool disabled) | Cold BatchSandbox every run (Pool disabled) | **Warm standing `WorkerPool` Pod** already running before `acquire` | Comparing cold Pods against a standing warm worker is only fair when declared explicitly AND standing worker cost is included in `SYS = K + F + S`. |

### 3.2 Six Mandatory Rules to Guarantee Fair Comparability in v2

1. **Move all one-time setup & metadata collection OUTSIDE every operation timer:** Creating namespaces, `WorkerPool`/`ActorTemplate`, querying `kubectl version`/`deployment` versions, and verifying worker placement must happen in a dedicated `prepare()` phase *before* `acquire_request` (or after `first_probe_pass` for post-hoc audit), never inside `LC01`/`LC02`.
2. **Enforce ONE identical completion boundary on all 4 platforms (`LC02`):** Do not stop timing at CRD `Ready=True` or `execd` health. On *every* platform, `LC02` starts immediately before the first per-session create/claim call (`acquire_request`) and ends **only** when the same non-mutating **First Verified Command** (e.g., printing a fresh nonce through the normal execution path) returns exact verified output.
3. **Eliminate hardcoded sleeps & standardize polling cadence:** Replace `time.sleep(2)` in `substrate.py:_start_proxy`, `time.sleep(2)` in `native_pod.py` / `substrate.py` readiness loops, and `time.sleep(0.5)` in `native_pod.py:_start_port_forward` with a **uniform fast backoff/poll interval** across all four adapters (e.g., `100 ms` exponential backoff capped at `250 ms`, or event-driven `kubectl wait` / Kubernetes WATCH) so polling quantization affects every platform identically.
4. **Never include benchmark instrumentation inside workload latency:** Run `trace_sha256` checks and `post_acquire` diagnostic samples *outside* `LC02` and `LC05`. Every timed segment starts immediately before `segment_request` and ends at verified completion (`terminal_validated` / `segment_checkpoint_pass`).
5. **Standardize graceful shutdown (`SIGTERM`) and distinguish logical vs. physical reclaim:** Add a clean `SIGTERM` handler to `/status_api_shim.py` (or standardize `terminationGracePeriodSeconds` across Pod-based platforms and disclose it explicitly) so `LC10`/`LC11` measure real control-plane + runtime teardown instead of a 30-second Python PID-1 timeout. Always report logical deletion (`LC10`) separately from physical reclamation (`LC11`) and declare standing worker pools explicitly.
6. **Align transport handling & warm/cold policies:**
   - Either use each platform's genuine native client path without artificial `time.sleep(...)` delays AND report `transport_connect` separately from `verify` inside `A0` (matched zero-gap control) vs. `A1` (native idle), so any constant transport cost cancels cleanly when comparing `A1 - A0`.
   - Declare **Cold vs. Pre-Warmed** explicitly: either compare all 4 platforms in their declared default posture (noting Substrate's standing `WorkerPool` and charging it in `SYS = K + F + S`) or add warm-pool configurations (`SIGs SandboxWarmPool`, `OpenSandbox Pool`) as explicit separate experimental cells.

---

## 4. Eight Additional Driver & Metric-Pipeline Bugs Found in v1 Code

Beyond the 6 adapter comparability asymmetries in Section 3, auditing `benchmark/metrics/`, `benchmark/scenarios/scenario_a.py`, `benchmark/validation/extract_cell_metrics.py`, and `benchmark/validation/acceptance.py` shows **0/38 v2 metrics are currently compliant** and surfaces **8 specific metric bugs**:

1. **Double-sampled monotonic timestamps (`scenario_a.py:84-108`, `recorder.py:32-36`):** `_phase()` samples `self.clock()` for `t0_mono`, `_event()` samples `self.clock()` again for in-memory events, and `EventRecorder.emit()` samples `self.clock()` a third time on write—so `t_end - t_begin` in `events.jsonl` does not exactly match logged `duration_s`.
2. **Resource sample stamped *before* SSH call (`scenario_a.py:124-134`):** `t = self.clock()` is recorded before `sample(handle)` runs `kubectl get pod` + SSH + `bash -s`, mis-stamping kernel counters whenever SSH latency spikes.
3. **`_idle()` subtracts `pause_transport()` and `suspend_sandbox()` from the idle window (`scenario_a.py:173-204`):** `deadline = t0 + idle_seconds` starts before `pause_transport()` and `suspend_sandbox()`, shortening actual suspended residence in `A2` and shrinking the sampled span relative to `idle_seconds`.
4. **Wrong call order in `explicit_suspend_resume` (`scenario_a.py:242-271`):** `_post_idle_followup()` calls `ensure_transport()` (polling `/health` up to 180 s) *before* calling `resume_sandbox()`, unlike `substrate_idle_diagnostic.py`, corrupting `LC09` and `LC06`.
5. **Metric extractor crashes on `None` and ignores `integrals_valid` (`extract_cell_metrics.py:71-75`):** `float(ri["cpu_seconds"])` / `float(ri["memory_gib_seconds"])` raises `TypeError` when `summarize_window()` returns `None`, and emits partial integrals without checking `ri["integrals_valid"]`.
6. **Silent timestamp-ordering & coverage edge cases (`resources.py:51-139`):** `integrate_cpu_seconds()` does not check `dt <= 0`; `measurement_coverage()` silently drops `dt <= 0` intervals without logging them in `skipped_intervals` and computes coverage over `points[-1].t_mono - points[0].t_mono` instead of the declared idle window duration.
7. **`cgroup_sample.py` cannot compute working set or RSS and is `cgroupfs`-only (`cgroup_sample.py:84-108`, `native_pod.py:524`):** Reads only `usage_usec` and `memory.current` (missing `memory.stat:inactive_file` and `anon`), fails on `systemd` cgroup paths, and `native_pod.py` passes `node_name` instead of `node_ip` to `probe_pod_cgroup_reclaim`.
8. **Acceptance filter gap in `explicit_suspend_resume` (`acceptance.py:380-402`):** Missing `sandbox_suspended`/`sandbox_resumed` events fail the overall verdict but are omitted from the `workload_fail` prefix filter, leaving `checks["workload_correctness"]["ok"] == True`.

---

## 5. Once Approved — Concrete Implementation Plan ("What to Change & How")

Once Bingrui and Chih-Kai approve the simplified ~10-metric core subset, the 6 comparability rules, and the `kube-prometheus-stack` + Grafana setup, here is the exact file-by-file plan (split cleanly into three parallelizable workstreams):

| Workstream | Target Files | Exact Changes to Make | Done / Acceptance Check |
| --- | --- | --- | --- |
| **A. Fix Driver, Timers & Adapter Comparability** *(P0/P1)* | `benchmark/metrics/recorder.py`, `benchmark/scenarios/scenario_a.py`, `benchmark/adapters/{base,native_pod,agent_sandbox,opensandbox_batch,substrate}.py`, `benchmark/workloads/sweperf/status_api_shim.py` | 1. Capture monotonic timestamp **once** in nanoseconds (`time.monotonic_ns`) at each semantic boundary and persist unchanged with `operation_id` / `logical_session_id`.<br>2. Move one-time setup (`namespace`, `WorkerPool`/`ActorTemplate`, version checks, placement audits) into `prepare()` *outside* `acquire`.<br>3. Add common non-mutating **First Verified Command** nonce probe (`LC02`) across all 4 adapters.<br>4. Remove hardcoded sleeps (`substrate.py` `time.sleep(2)`, `native_pod.py` `0.5 s`/`2 s`) and standardize fast backoff (`100–250 ms`) or `WATCH`.<br>5. Move `trace_sha256` & diagnostic samples outside `LC02`/`LC05`; add `A0` matched zero-gap mode; fix `resume_sandbox` before `ensure_transport` & post-suspend idle timer.<br>6. Add clean `SIGTERM` handler in `status_api_shim.py` and separate `logical_deleted` (`LC10`) vs. `reclaim_confirmed` (`LC11`) events. | Offline unit tests covering exact endpoint arithmetic, zero hardcoded sleeps, `A0`/`A1`/`A2` ordering, and clean `SIGTERM` shutdown. |
| **B. Standard Observability (`kube-prometheus-stack` + Grafana) & Offline Analyzer** *(P1)* | `deploy/monitoring/` *(new)*, `benchmark/metrics/prometheus_export.py` *(new)*, `benchmark/validation/{extract_cell_metrics,acceptance}.py`, `benchmark/metrics/resources.py` | 1. Add stripped-down `kube-prometheus-stack` Helm install (Prometheus + cAdvisor + **Grafana** + `node-exporter`, Alertmanager disabled, 24 h retention), pinned to CP or a dedicated 3rd monitoring VM on `paradoxe` (never worker VM).<br>2. Freeze non-overlapping `K/F/S/B` component scope manifest.<br>3. Add pre/post matched no-session baseline windows (`5–10 s` scrape over steady windows).<br>4. Build Prometheus HTTP API (`/api/v1/query_range`) exporter + offline analyzer computing `RC01`–`03`, `RC06`–`07`, `CP01`/`CP03`, `QR01`/`QR04`/`QR05`, and diagnostic `container_memory_rss` (fixing `extract_cell_metrics.py` `None`/`integrals_valid` bugs and `resources.py` `dt <= 0` handling).<br>5. Create one clean Grafana pilot dashboard (`K/F/S` mCPU, Working Set + RSS MiB, API writes/s). | Known CPU/memory load calibration fixture; offline analyzer unit tests for resets, gaps, baselines, and partial coverage; live pilot visual cross-check in Grafana. |
| **C. Workload Manifest, New Traces & 4-Platform v2 Gate** *(P0/P2)* | `benchmark/run.py`, `benchmark/configs/`, `benchmark/verifiers/`, `benchmark/validation/gate.py` | 1. Introduce declarative **Workload Manifest** (image/trace digest, variable segments, verifier selector, deadlines) so `ScenarioADriver` has zero hardcoded Django steps; fix `run.py` ignoring `platform.native_pod`/`substrate` blocks.<br>2. Reproduce & fix the CP Git metadata preflight failure offline.<br>3. Onboard **2 additional real repository traces** with independent cumulative verifiers.<br>4. Add a **separately versioned 4-platform v2 validation gate** (8 cells/workload: `A0` + `A1` on 4 VM platforms; `A2` gated separately), preserving v1 gates untouched. | Second synthetic/real manifest runs through unchanged driver & extractor; 4-platform v2 gate passes offline fixtures before any authorized live pilot. |

---

## 6. Other Repo & Deploy Discrepancies to Clean Up Under P0/P1

1. `deploy/test_g5k_policy.py:181` currently fails against `deploy/cluster-enoslib/00-config.toml:7` (`job_type = ["night"]`).
2. `benchmark/run.py:248-280` ignores YAML `platform.native_pod` / `platform.substrate` blocks and `workload.ranges`, and hardcodes `expected_trace_sha256_runtime_verified=True` even when unset.
3. `benchmark/README.md:45` states `runtime.env` may contain `GIT_SHA`, contradicting `benchmark/runtime_env.py:24` which forbids it; `run_controlled_matrix.sh` still defaults to superseded `scenario_a_ghcr_status_api.yaml` (`6103c724`) instead of frozen `..._fast_nc_v1.yaml` (`12fbe34d`).
4. `deploy/agent-sandbox/install.sh` pulls floating `releases/latest` instead of a pinned `v1.0.x` tag.
