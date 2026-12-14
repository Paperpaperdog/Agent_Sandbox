# Scenario A — VM eight-cell validation analysis (2026-12-14)

**Classification:** `phase=validation`, `repeats=1`. **Not** formal repeated experiments.
Status: **`PASS_WITH_BATCH_RETRY`** on tip `ea1e753` / OAR `4385937`.

| Item | Value |
| --- | --- |
| Git tip | `ea1e753b5021f8848390e56bbdbeb56449c26f88` |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| Config SHA | `ed498424…` (workload image/trace/steps/idle unchanged vs Dec 11/13) |
| Eight-cell stamp | `20261214T150902Z` (6/8 PASS; Batch ref FAIL) |
| Batch retry stamp | `20261214T162349Z` (ref+idle PASS) |
| Preserve | `~/preserve/scenario_a_vm_eight_cell_20261214T154720Z/` |
| Research mirror | `artifacts/.../preserve_20261214T154720Z/` (`PRESERVE_VERIFICATION.json` ok) |

## Cell outcomes

| Platform | reference | idle | Notes |
| --- | --- | --- | --- |
| native_pod | PASS | PASS | `…T150902Z` |
| substrate | PASS | PASS | `…T150902Z` |
| agent_sandbox | PASS | PASS | `…T150902Z` |
| opensandbox_batch | FAIL then PASS | PASS (retry) | FAIL=`MISSING_API_KEY`; retry `…T162349Z` |

Single-matrix `vm_stratum_gate.json` for `…T150902Z` is **false** (Batch FAIL under
`STOP_ON_FAIL`). Authoritative Batch PASS cells are the retry matrix. Combined
platform coverage for the VM stratum on this tip is **8/8 PASS** across the two
stamps; do not claim a single unbroken eight-cell gate artifact.

## Batch FAIL root cause

`runtime.env` on the CP had an **empty** `OPEN_SANDBOX_API_KEY=` after a GIT_SHA
scrub. Keyfile `/root/opensandbox-api-key.txt` remained valid. Acquire failed in
0.44s with `[MISSING_API_KEY]`. Restored key from keyfile; Batch create/destroy
smoke OK; authorized retry PASS. See
`live_deploy_20261214T154720Z/batch_fail_MISSING_API_KEY.md`.

## Compact latencies (seconds)

| Cell | Acquire | First exec | Cleanup | Idle CPU∫ (3) | Idle mem GiB·s |
| --- | ---: | ---: | ---: | --- | --- |
| NP ref | 2.848 | 1.106 | 31.774 | n/a | n/a |
| NP idle | 2.852 | 0.847 | 31.764 | 0.027 / 0.027 / 0.028 | 3.15 / 3.90 / 3.90 |
| Sub ref | 3.349 | 1.753 | 0.375 | n/a | n/a |
| Sub idle | 2.758 | 1.749 | 0.369 | 1.444 / 1.406 / 1.432 | 19.56 / 20.65 / 21.16 |
| AS ref | 1.270 | 1.238 | 31.399 | n/a | n/a |
| AS idle | 1.270 | 1.231 | 31.514 | 0.027 / 0.027 / 0.027 | 3.16 / 4.02 / 4.02 |
| Batch ref (retry) | 2.336 | 1.740 | 2.238 | n/a | n/a |
| Batch idle (retry) | 1.955 | 1.754 | 1.266 | 0.186 / 0.191 / 0.182 | 13.95 / 15.01 / 15.06 |

All PASS cells: physical reclaim **true**, idle coverage 1.0 where idle ran.

## Accounting boundaries (do not pool)

| Platform | Resource source |
| --- | --- |
| Native Pod / Agent Sandbox | `cgroup_v2_ssh` (Guaranteed pod) |
| Substrate | `worker_pod_cgroup_v2_ssh` (not actor-isolated) |
| OpenSandbox Batch | `opensandbox_batch_pod_cgroup_v2_ssh` |

## Placement asymmetry (do not ignore)

Raw Dec 14 idle observations:

| Platform | Node | Role | QoS (observed) |
| --- | --- | --- | --- |
| Native Pod / Substrate / Agent Sandbox | `virtual-158-28-2` | worker | Guaranteed (NP/AS) |
| OpenSandbox Batch (retry) | `virtual-158-28-1` | control-plane | Burstable |

Batch landed on the CP because the chart default BatchSandbox template includes
`tolerations: [{operator: Exists}]`, so pods tolerate the control-plane
NoSchedule taint. NP/AS lacked that toleration and stayed on the worker.
Batch create also omitted matching `resource_requests`, yielding Burstable QoS
while NP/AS used equal requests/limits (Guaranteed).

**Impact:** CP vs worker placement and Burstable vs Guaranteed can change
scheduling latency, cgroup reclaim paths, and idle CPU/memory integrals.
Treat Dec 14 Batch latency/resource numbers as **not directly comparable** to
worker-placed NP/AS/Substrate cells. Follow-up unbroken eight-cell runs must
pin all four platforms to the same worker and verify placement before PASS.

Classification remains **`PASS_WITH_BATCH_RETRY`**. The failed
`…T150902Z` `vm_stratum_gate` stays false.

## vs Dec 11 / 13 NP+Substrate (validation only)

| Dimension | D11/D13 | D14 eight-cell |
| --- | --- | --- |
| Git | `f8a3fb5` / `29b0039` | `ea1e753` |
| Config SHA | `2ad3a8b3…` | `ed498424…` (+disk + OS platform blocks) |
| Platforms | NP+Sub only | NP+Sub+AS+Batch |
| NP/AS idle mem | ~3.1–3.9 GiB·s | ~3.2–4.0 GiB·s (same band) |
| Sub idle mem | ~18.8–21.0 GiB·s | ~19.6–21.2 GiB·s |
| Batch idle mem | n/a | ~14.0–15.1 GiB·s |

Machine-readable: `live_deploy_20261214T154720Z/cell_metrics_vm_eight_cell.json`.
