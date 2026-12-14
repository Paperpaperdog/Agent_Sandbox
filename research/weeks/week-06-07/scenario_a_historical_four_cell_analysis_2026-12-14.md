# Scenario A — Historical four-cell analysis (2026-12-14)

**Classification:** Both campaigns are **validation** (`phase=validation`, `repeats=1`,
`full_campaign_gate=false`). They are **not** formal repeated experiments.

Primary matrix roots (do **not** double-count `matrix_*_results` duplicates):

| Campaign | Preserve | Matrix | Gate |
| --- | --- | --- | --- |
| Dec 11 OAR `4381822` | `preserve_20261211T131105Z/` | `matrix_20261211T150845Z/` | 4/4 PASS |
| Dec 13 OAR `4385057` | `preserve_20261213T144052Z/` | `matrix_20261213T160651Z/` | 4/4 PASS |

Identical image `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` and config SHA
`2ad3a8b3…`. Dec 11 git SHA `f8a3fb5…`; Dec 13 recorded `29b0039…` while the deploy tip
included working-tree prepare/`ssh -n`/test fixes (`tip_note=prepare_ssh_fix_plus_runsc128`,
substrate logs: dirty tree).

`matrix_*` and `matrix_*_results` have byte-identical `events.jsonl` per cell — **one session each**.
Raw artifacts were not modified.

## Cross-cutting findings

1. **Native idle stayed RUNNING** on both platforms (no auto-suspend).
2. **Substrate** `auto_suspend_on_idle=false` / client-explicit SuspendActor only (Dec 13 policy).
3. **Accounting boundaries differ:** Native Pod `cgroup_v2_ssh` pod cgroup vs Substrate
   `worker_pod_cgroup_v2_ssh` worker-pod cgroup (not actor-isolated). Dec 13 labels
   `accounting_boundary=worker_pod_cgroup_not_isolated_actor`.
4. Dec 13 Substrate idle: primary worker-pod samples OK (coverage 1.0); optional
   `actor_sandbox_cgroup` probes failed with `exec: "bash"` missing — **138** samples
   (46 × 3 idle windows). These must not replace campaign worker-pod integrals.
5. Lifecycle identity continuity: Native Pod `phase=Running`; Substrate
   `ACTOR_STATE_RUNNING` throughout idle observations.
6. Logical deletion and physical reclaim reported **true** for all eight cells.

## Compact latencies (seconds)

| Cell | Acquire | First exec | Cleanup | Idle CPU∫ (3 windows) | Idle mem GiB·s |
| --- | ---: | ---: | ---: | --- | --- |
| D11 native ref | 2.872 | 0.863 | 31.937 | n/a | n/a |
| D11 native idle | 2.874 | 0.861 | 31.792 | 0.038 / 0.027 / 0.028 | 3.14 / 3.89 / 3.89 |
| D11 substrate ref | 2.830 | 1.733 | 0.395 | n/a | n/a |
| D11 substrate idle | 2.792 | 1.771 | 0.379 | 1.166 / 1.153 / 1.128 | 19.88 / 20.90 / 19.63 |
| D13 native ref | 2.884 | 1.880 | 31.876 | n/a | n/a |
| D13 native idle | 2.890 | 0.851 | 31.731 | 0.029 / 0.028 / 0.028 | 3.16 / 3.91 / 3.91 |
| D13 substrate ref | 3.262 | 1.816 | 0.350 | n/a | n/a |
| D13 substrate idle | 2.777 | 1.884 | 0.397 | 1.385 / 1.338 / 1.341 | 18.78 / 20.46 / 21.02 |

Idle mem integrals ~3.1–3.9 GiB·s (native) vs ~18.8–21.0 GiB·s (substrate) — **not**
apples-to-apples with actor-isolated cost.

## Per-cycle replay / verify and post-idle timing (seconds)

### December 11

| Cell | Replay cycles | Verify cycles | Post-idle transport | Post-idle ckpt verify |
| --- | --- | --- | --- | --- |
| native idle | 0.519 / 1.530 / 1.021 / 1.022 | 0.520 / 0.740 / 0.730 / 0.715 | 0.509 / 0.507 / 0.507 | 1.028 / 1.239 / 1.215 |
| substrate idle | 1.178 / 1.715 / 1.714 / 2.388 | 0.783 / 1.057 / 1.038 / 1.062 | 2.038 / 2.039 / 2.041 | 2.779 / 3.127 / 3.145 |
| native ref | 0.518 / 1.529 / 1.026 / 1.022 | 0.525 / 0.745 / 0.749 / 0.752 | n/a | n/a |
| substrate ref | 1.185 / 1.726 / 1.690 / 2.251 | 0.766 / 1.129 / 1.105 / 1.109 | n/a | n/a |

### December 13

| Cell | Replay cycles | Verify cycles | Post-idle transport | Post-idle ckpt verify |
| --- | --- | --- | --- | --- |
| native idle | 0.515 / 1.024 / 1.022 / 1.023 | 0.509 / 0.718 / 0.709 / 0.723 | 0.509 / 0.506 / 0.507 | 1.011 / 1.220 / 1.220 |
| substrate idle | 1.179 / 1.722 / 1.191 / 2.272 | 0.749 / 1.028 / 1.043 / 1.081 | 2.040 / 2.037 / 2.038 | 2.791 / 3.095 / 3.079 |
| native ref | 1.527 / 1.526 / 1.020 / 1.021 | 0.533 / 0.775 / 0.766 / 0.746 | n/a | n/a |
| substrate ref | 1.185 / 1.715 / 1.166 / 2.267 | 0.738 / 1.066 / 1.022 / 1.080 | n/a | n/a |

## Resource measurement coverage

| Idle cell | Samples/window | CPU coverage | Source |
| --- | ---: | ---: | --- |
| D11 native | 48 | 1.0 | `cgroup_v2_ssh` |
| D11 substrate | 47 | 1.0 | `worker_pod_cgroup_v2_ssh` |
| D13 native | 48 | 1.0 | `cgroup_v2_ssh` |
| D13 substrate | 46 | 1.0 | `worker_pod_cgroup_v2_ssh` (+ 46 actor probe fails/window) |

Detail tables live under each cell’s `events.jsonl`, `*.acceptance.json`, and campaign
`validation_gate.json`.
