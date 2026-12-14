# Scenario A — Unbroken VM eight-cell analysis (content tip `44228aa`)

**Classification:** `phase=validation`, `repeats=1`, `APPROVE_REPEATS=0`.  
**Not** formal repeated experiments / Fast / suspend-resume.

| Item | Value |
| --- | --- |
| Content tip (campaign SHA) | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Prior tip (blocked) | `55a10e0…` (WorkerPool `template.spec` rejected) |
| OAR | `4386406` (`paradoxe-42`, walltime 12h; matrix used existing reservation) |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| Config | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d…` |
| Trace / idle / resources | `67e2693…` / 243 s / `2`+`4Gi`+`2Gi` |
| Python | CPython **3.14.11** (offline **176 OK**) |
| Matrix stamp | `20261214T215125Z` (unbroken; `STOP_ON_FAIL=1`) |
| `vm_stratum_gate.json` | **`gate_pass: true`**, `stratum_complete: true` |
| Preserve | `~/preserve/scenario_a_vm_eight_cell_20261214T172606Z/` |
| Campaign mirror | `artifacts/.../live_deploy_20261214T172606Z/` |

Historical Dec 14 VM eight-cell on `ea1e753` / `6103c724…` remains
`PASS_WITH_BATCH_RETRY` with a false original `vm_stratum_gate` — **not rewritten**.

## Freeze bump that unblocked Substrate

At `55a10e0`, Substrate smoke failed:

```text
strict decoding error: unknown field "spec.template.spec"
```

CRD `workerpools.ate.dev` v1 places `nodeSelector` on `spec.template` (not
`template.spec`). Content tip `44228aa` maps the worker pin correctly and adds a
unit regression. Workload image/config/trace/idle/acceptance unchanged.

## Cell outcomes (single unbroken matrix)

| Platform | reference | idle | Node | Notes |
| --- | --- | --- | --- | --- |
| native_pod | PASS | PASS | `virtual-158-28-2` | Guaranteed pod cgroup |
| substrate | PASS | PASS | `virtual-158-28-2` | WorkerPool `template.nodeSelector` pin |
| agent_sandbox | PASS | PASS | `virtual-158-28-2` | Guaranteed sandbox |
| opensandbox_batch | PASS | PASS | `virtual-158-28-2` | Worker-pinned template; no Exists |

All eight acceptance verdicts **PASS**. Logical delete + physical reclaim **true**
on every cell. Idle measured ≈243 s × 3 windows with coverage 1.0.

## Compact latencies (seconds)

| Cell | Acquire | First exec | Cleanup | Idle CPU∫ (3) | Idle mem GiB·s (3) |
| --- | ---: | ---: | ---: | --- | --- |
| NP ref | 2.931 | 0.859 | 31.903 | n/a | n/a |
| NP idle | 2.905 | 0.845 | 31.822 | 0.029 / 0.028 / 0.030 | 3.16 / 3.92 / 3.92 |
| Sub ref | 2.991 | 1.787 | 0.388 | n/a | n/a |
| Sub idle | 2.814 | 1.740 | 0.382 | 1.632 / 1.578 / 1.558 | 19.50 / 20.72 / 21.23 |
| AS ref | 1.337 | 1.224 | 31.374 | n/a | n/a |
| AS idle | 1.324 | 1.251 | 31.591 | 0.031 / 0.028 / 0.027 | 3.17 / 4.04 / 4.04 |
| Batch ref | 1.646 | 1.759 | 2.270 | n/a | n/a |
| Batch idle | 1.848 | 1.760 | 1.274 | 0.254 / 0.253 / 0.282 | 13.59 / 14.67 / 14.70 |

## Accounting boundaries (do not pool)

| Platform | Resource source | Idle cgroup class path |
| --- | --- | --- |
| Native Pod / Agent Sandbox | `cgroup_v2_ssh` | Guaranteed `kubepods/pod…` |
| Substrate | `worker_pod_cgroup_v2_ssh` | Burstable worker pod (limits>requests on WorkerPool) |
| OpenSandbox Batch | `opensandbox_batch_pod_cgroup_v2_ssh` | Burstable pod (BestEffort `execd-installer` init); main sandbox container Guaranteed contribution |

Substrate and Batch idle CPU/memory integrals are **higher** than NP/AS for
platform-local reasons (worker-pool / init-container accounting), not because of
cross-node placement. Do not rank platforms from one validation pass.

## Placement (resolved vs historical)

| Platform | This matrix (`44228aa`) | Historical `ea1e753` Batch |
| --- | --- | --- |
| NP / Sub / AS / Batch | all on worker `virtual-158-28-2` | Batch on CP `virtual-158-28-1` |

BatchSandbox overlay `scenario-a-batchsandbox-template` pins
`kubernetes.io/hostname=virtual-158-28-2` without Exists. Smoke confirmed
placement_ok; pod QoS remains Burstable solely due to BestEffort init
`execd-installer` (documented; main container requests=limits).

## Smokes before matrix

| Platform | Result |
| --- | --- |
| Native Pod | PASS (Guaranteed, worker) — earlier in campaign |
| Agent Sandbox | PASS (Guaranteed CR, worker) |
| Agent Substrate | PASS on `44228aa` (placement + reclaim) |
| OpenSandbox Batch | PASS (worker pin; auth OK) |

Failed Substrate smoke evidence from `55a10e0` preserved under
`failed_smokes_pre_workerpool_fix/`.

## Aggregate readiness note

Bare-metal Fast clean-SHA gate on `55a10e0` is preserved
(`preserve_fast_bm_frozen_20261214T180803Z/`, `gate_pass: true`) and **must not
be rewritten**. Aggregate still requires **identical** committed `git_sha` across
strata — coordinate Fast re-run on `44228aa` or an explicit dual-SHA plan before
`aggregate_campaign_gate.json`.

## Artifacts

- `vm_stratum_gate.json` / `validation_gate.json` / `matrix_report.json`
- Per-cell run dirs under `matrix_20261214T215125Z_results/`
- Console: `eight_cell.console.log` (`MATRIX_EXIT=0`)
