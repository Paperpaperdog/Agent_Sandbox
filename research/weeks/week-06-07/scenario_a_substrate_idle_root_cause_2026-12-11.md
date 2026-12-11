# Substrate native idle — root-cause analysis (11 December 2026)

**Scope:** Why `substrate_idle_s1` on OAR `4381822` observed **zero** suspensions
across three ~243 s idle windows (142 lifecycle observations, all
`ACTOR_STATE_RUNNING`).

**Pins:** Agent_Sandbox tip at matrix time `f8a3fb5`; Substrate upstream
`90c70ed99d806e449f2061c81c67e1be0adc6e67`; frozen config
`benchmark/configs/scenario_a_ghcr_status_api.yaml`.

**Primary evidence:**  
`artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_20261211T131105Z/matrix_20261211T150845Z_results/substrate_idle_s1/`

## Verdict (confirmed)

**Category 1 — Automatic suspension is unsupported / not enabled for this
configuration.** Substrate’s documented native behavior is that **suspend is
client-explicit**: a harness or higher-level system must call `SuspendActor`
(`kubectl-ate suspend actor`). The platform does **not** auto-suspend actors
after an inactivity TTL on ActorTemplate.

Scenario A `native_idle` correctly **does not** call `suspend_sandbox`; it only
pauses the client proxy. Therefore remaining in `ACTOR_STATE_RUNNING` for
3×243 s is **consistent with documented Substrate behavior**, not a missed
observation of suspension.

## Evidence

### 1. Upstream / product documentation (confirmed)

| Source | Statement |
| --- | --- |
| [Suspend an actor — Learn Agent Substrate](https://learn.agentsubstrate.dev/flows/suspend-actor) | “Suspend is explicit, and a client or a higher-level system calls `SuspendActor` when it decides an actor is idle.” Golden-snapshot reconciler is the other caller. |
| [GKE / sessions blog](https://developers.googleblog.com/agents-are-sessions-not-requests-size-gke-node-pools-for-ai-agent-sessions/) | “Agent Substrate does not suspend an idle actor by itself (#424), so your agent harness … calls the suspend API after an idle timeout.” |
| GitHub issue [#483](https://github.com/agent-substrate/substrate/issues/483) | Proposes optional self-suspend / idle_probe; **not** a shipped ActorTemplate idleTimeout. Points further work to #424. |
| API guide (`wakeupProbe`) | One-shot gate on **`ResumeActor`**, not a continuous readiness poll while RUNNING. |

### 2. Our ActorTemplate / adapter (confirmed)

Created fields (see `benchmark/adapters/substrate.py` `_ensure_pool_and_template`):

- `wakeupProbe.httpGet` `/health:80`, `timeoutSeconds: 60`
- `snapshotConfig.preferredFidelity: SNAPSHOT_FIDELITY_MEMORY`
- WorkerPool `sweperf`, class `gvisor`, replicas 1

**Absent:** any `idleTimeout`, `autoSuspend`, inactivity TTL, or idle_probe field
in the template YAML we apply. Live `native_idle_policy` meta recorded only
wakeupProbe + snapshot fidelity + client transport pause flags.

Grid'5000 adaptation patch at
`…/live_deploy_20261210T134702Z/substrate_pull/.state/substrate-source.patch`
(105 lines) contains no idle/auto-suspend policy changes.

### 3. Scenario A control flow (confirmed)

`benchmark/scenarios/scenario_a.py` `_idle`:

1. `pause_transport()` → stops `kubectl-ate proxy` (no workload HTTP).
2. Calls `suspend_sandbox` **only** if `experiment_kind == explicit_suspend_resume`.
3. Passive loop every 5 s: `sample_resources` + `observe_lifecycle` (kubectl get actor + worker-pod cgroup SSH).
4. Explicitly does **not** resume transport before return.

Live events for `substrate_idle_s1` (`run_id=afc223aa07a2`):

| Metric | Value |
| --- | --- |
| `lifecycle_observe` | 142 |
| Unique actor states | `ACTOR_STATE_RUNNING` only |
| State transitions | 0 |
| Measured idle gaps | 243.377 / 243.373 / 243.409 s |
| `transport_paused` | 3 |
| Mid-idle workload `/health` or `/status` | 0 |

### 4. Positive control already exists (confirmed, separate experiment)

Deploy `05-verify.sh` / Counter lifecycle and T2 django four-cycle demonstrate
**explicit** suspend → resume with state preserved. Those rows must **not** be
pooled with native-idle Scenario A measurements
(`scenario_a_measurement_contract.md`).

## Category evaluation

| Category | Status |
| --- | --- |
| 1. Auto-suspend unsupported / disabled | **Confirmed** — product docs + our template |
| 2. Idle duration insufficient | **Not the primary explanation** — no timeout to wait for; 243 s is Copilot median study idle, not a Substrate threshold (`research/evidence-to-scenarios.md`) |
| 3. Instrumentation prevents suspend | **Unlikely as root cause** — even with zero instrumentation, auto-suspend is not documented; residual hypothesis only if a future idle_probe ships |
| 4. Suspension missed by observation | **Rejected** for this run — 138 `idle_window` samples all RUNNING; Counter/T2 prove SUSPENDED is observable when it occurs |
| 5. Deployment / implementation defect | **No defect relative to native-idle contract** — PASS cells correctly observed native policy = stay RUNNING |

## Hypotheses (unresolved / secondary)

- H1: Future Substrate idle_probe / self-suspend (#483/#424) may change native policy; re-check against pin notes before claiming “no auto-suspend” for newer commits.
- H2: Every-5s `kubectl-ate get` / SSH cgroup sampling **might** affect a hypothetical future activity detector; diagnostic plan isolates this (see companion diagnostic doc).
- H3: Worker-pod cgroup CPU still rose ~1.1–1.2 s per gap — consistent with shared worker overhead, **not** proof of client keepalive.

## Recommendations

1. Treat Substrate native-idle **scientific result** as: *client transport paused; actor remained RUNNING; memory fidelity available only via explicit SuspendActor.*
2. Do **not** label `post_idle_*` latencies as “resume latency” for Substrate native-idle rows (no suspend occurred).
3. Keep `explicit_suspend_resume` as a **mechanism** experiment with separate labels.
4. Run the offline-prepared diagnostic (companion plan) on the next authorized reservation to compare minimal vs instrumented observation — optional confirmation, not required to explain the PASS run.
5. Record `suspend_policy: client_explicit_SuspendActor_only` in adapter meta (code follow-up) so future gates/readers do not assume auto-suspend.
