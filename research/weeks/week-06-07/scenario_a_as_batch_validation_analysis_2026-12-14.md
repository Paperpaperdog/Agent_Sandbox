# Scenario A — Agent Sandbox + OpenSandbox Batch live validation analysis (2026-12-14)

**Classification:** `phase=validation`, `repeats=1`. **Not** formal repeated experiments.
Do not pool these cells with Dec 11/13 NP/Substrate sessions as a repeated-campaign
dataset without an authorized `APPROVE_REPEATS` gate.

| Item | Value |
| --- | --- |
| OAR | `4385937` (paradoxe-37, walltime 8h) |
| CP / worker | `10.158.28.1` / `10.158.28.2` |
| Git at run | `2b5ec12` |
| Evidence commit (status + install fixes) | `ae76682` |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` |
| Trace | `67e2693…` |
| Config SHA | `ed498424…` |
| Durable preserve | `~/preserve/scenario_a_as_batch_20261214T125243Z/` |
| Research mirror | `artifacts/.../preserve_20261214T125243Z/` (`PRESERVE_VERIFICATION.json` ok) |

## Cell outcomes

| Cell | Stamp | Verdict |
| --- | --- | --- |
| AS reference (first) | `…T132405Z` | **FAIL** (Pending / Insufficient memory) |
| AS reference (retry) | `…T135213Z` | **PASS** |
| AS idle | `…T135213Z` | **PASS** |
| Batch reference | `…T140610Z` | **PASS** |
| Batch idle | `…T140610Z` | **PASS** |

Primary artifacts per PASS cell: `events.jsonl`, `run_meta.json`, `*.acceptance.json`,
`matrix_meta.json`, `matrix_report.json`, `validation_gate.json`. FAIL cell preserves
acquire-timeout events + acceptance FAIL +
[`diagnosis/scheduling_failure.md`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_20261214T125243Z/matrix_agent_sandbox_20261214T132405Z/diagnosis/scheduling_failure.md).

Machine-readable extracts:
[`cell_metrics_20261214.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T125243Z/cell_metrics_20261214.json),
[`cell_metrics_historical_np_substrate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T125243Z/cell_metrics_historical_np_substrate.json).

## Scheduling failure (initial AS reference)

Sandbox `sweperf-34546e200f` never left Pending (180s ready timeout). Scheduler:

> 0/2 nodes are available: 1 Insufficient memory, 1 node(s) had untolerated taint(s).

Worker held OpenSandbox defaults: gateway **×2** + server **×1** at **4Gi** requests
each (~12Gi) on ~15.5Gi allocatable — no room for Guaranteed **4Gi** AS workload.
Mitigation: gateway replicas=1, gateway/server requests=512Mi, worker image pre-pull.
Made reproducible in `deploy/opensandbox/install-batch.sh` via
`OPENSANDBOX_GATEWAY_REPLICAS` / `OPENSANDBOX_*_MEMORY_REQUEST` (default relief on).
Preflight: `benchmark/scripts/cluster_capacity_preflight.py` (+ unit tests).

## Compact latencies (seconds) — Dec 14 PASS cells

| Cell | Acquire | First exec | Cleanup | Idle CPU∫ (3) | Idle mem GiB·s |
| --- | ---: | ---: | ---: | --- | --- |
| AS ref | 1.267 | 1.218 | 31.878 | n/a | n/a |
| AS idle | 1.284 | 1.233 | 31.321 | 0.029 / 0.029 / 0.029 | 3.17 / 4.06 / 4.06 |
| Batch ref | 17.220 | 1.727 | 2.250 | n/a | n/a |
| Batch idle | 1.558 | 1.922 | 1.267 | 0.243 / 0.244 / 0.268 | 13.93 / 14.96 / 15.19 |

Batch reference acquire (17.2s) includes cold create after smoke/prior work; idle acquire
is warm (~1.6s). AS cleanup (~31s) matches Native Pod pod-delete reclaim class; Batch
cleanup is ~1–2s.

### Per-cycle replay / verify and post-idle timing (seconds)

| Cell | Replay cycles | Verify cycles | Post-idle transport | Post-idle ckpt verify |
| --- | --- | --- | --- | --- |
| AS idle | 0.850 / 1.487 / 1.473 / 1.481 | 0.255 / 0.474 / 0.455 / 0.463 | *(no `post_idle_transport` events)* | 0.248 / 0.464 / 0.461 |
| AS ref | 0.859 / 1.481 / 1.469 / 1.477 | 0.253 / 0.478 / 0.464 / 0.461 | n/a | n/a |
| Batch idle | 1.334 / 2.041 / 1.338 / 1.333 | 0.433 / 0.755 / 0.734 / 0.735 | 0.232 / 0.233 / 0.231 | 0.665 / 0.971 / 0.967 |
| Batch ref | 1.330 / 2.038 / 1.329 / 1.329 | 0.432 / 0.755 / 0.733 / 0.732 | n/a | n/a |

Batch recorded `transport_paused` ×3 and `post_idle_transport` ×3 (passive idle).
AS idle did not emit `post_idle_transport` (adapter has no pause/resume transport
hooks comparable to Batch/NP); checkpoint verification latencies are still present.

## Lifecycle, identity, reclaim

| Cell | Resource source | Lifecycle during idle | Identity continuity | Logical delete | Physical reclaim |
| --- | --- | --- | --- | --- | --- |
| AS | `cgroup_v2_ssh` (pod) | `phase=Running`, Ready=True | same sandbox/pod UID | true | true |
| Batch | `opensandbox_batch_pod_cgroup_v2_ssh` | Ready observations via Batch CR/pod | BatchSandbox + pod cgroup id | true | true |

Idle coverage: CPU/memory coverage ratio **1.0** on all three windows for both
platforms. Sample counts ~48/window class (see metrics JSON).

## Comparison vs Dec 11 / Dec 13 Native Pod + Substrate

**Do not treat as formal repeats.** Labelled environment differences:

| Dimension | D11 NP/Sub | D13 NP/Sub | D14 AS/Batch |
| --- | --- | --- | --- |
| OAR | `4381822` | `4385057` | `4385937` |
| Git SHA | `f8a3fb5…` | `29b0039…` (dirty tip note) | `2b5ec12…` |
| Config SHA | `2ad3a8b3…` | `2ad3a8b3…` | `ed498424…` |
| Config delta | — | — | Adds `disk: 2Gi` + OS Batch/Fast platform blocks only; **workload image/trace/steps/idle unchanged** |
| Platforms | NP + Substrate | NP + Substrate | AS + Batch |
| Accounting | NP `cgroup_v2_ssh`; Sub `worker_pod_cgroup_v2_ssh` | same (+ Sub actor probe fails) | AS `cgroup_v2_ssh`; Batch `opensandbox_batch_pod_cgroup_v2_ssh` |

### Cross-campaign latency snapshot (validation only)

| Cell | Acquire | First exec | Cleanup | Idle mem GiB·s (window 2) |
| --- | ---: | ---: | ---: | ---: |
| D11 NP idle | 2.874 | 0.861 | 31.792 | 3.89 |
| D13 NP idle | 2.890 | 0.851 | 31.731 | 3.91 |
| D14 AS idle | 1.284 | 1.233 | 31.321 | 4.06 |
| D11 Sub idle | 2.792 | 1.771 | 0.379 | 20.90 |
| D13 Sub idle | 2.777 | 1.884 | 0.397 | 20.46 |
| D14 Batch idle | 1.558 | 1.922 | 1.267 | 14.96 |

**Accounting boundaries are not interchangeable:** Substrate worker-pod integrals and
Batch burstable pod-cgroup integrals must not be pooled with Guaranteed pod cgroup
(NP/AS) as equal “sandbox cost”. AS idle mem integrals (~3.2–4.1 GiB·s) sit in the
same band as Native Pod; Batch (~14–15 GiB·s) is a different QoS/cgroup boundary.

## OAR `4385937` readiness (checked ~15:35–15:40 CET)

| Check | Result |
| --- | --- |
| State | **Running** |
| Walltime | 8h from ~13:53:31 → end ~21:53; **~6.3h remaining** at check |
| Nodes | Both Ready (v1.36.2) |
| AS / OS controllers | Running |
| OS capacity relief | gateway×1 @512Mi, server @512Mi (still applied) |
| Port-forward health | OK |
| Capacity preflight | free ≈14.5 GiB ≥ 4.5 GiB required (**ok**) |

**Suitability for full eight-cell VM validation:** cluster is healthy enough *if*
authorized soon, with Substrate install + image pins + capacity preflight first.
Eight idle-heavy cells need substantial walltime (order ~1.5–3+ h depending on
Substrate). Prefer a **clean committed tip** that includes capacity relief + this
evidence before launching. **No campaign start without explicit authorization.**

## Full eight-cell VM plan (ready on next clean SHA — do not launch)

See updated
[`scenario_a_five_platform_live_campaign_plan_2026-12-14.md`](scenario_a_five_platform_live_campaign_plan_2026-12-14.md).
Summary: clean tip → capacity preflight → Substrate deploy/pin → matrix
`PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch"` ×
`MODES="reference idle"` with `STOP_ON_FAIL=1`, `REQUIRE_PRESERVE=1`, unique
`PRESERVE_DIR`, **no** `APPROVE_REPEATS`.
