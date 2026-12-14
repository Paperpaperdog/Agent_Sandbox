# Natalia coordination — final shared campaign SHA (VM stratum)

**Purpose:** Freeze the **code tip** and **workload contract** for the next
unbroken eight-cell VM validation so Fast integration can land without forcing
a second VM revalidation.

Historical evidence on tip `ea1e753` / OAR `4385937` remains
**`PASS_WITH_BATCH_RETRY`**; do **not** rewrite its failed `vm_stratum_gate`.

## Proposed shared tip (coordinate confirmation)

| Item | Value |
| --- | --- |
| **Proposed campaign Git SHA** | `d0a80727b2b386a50c427a5b75a6a69b4cf92ba4` |
| Hardening ancestor | `6bfa2f6d0efc5a1f7f1c7b15deddb275da9a9e53` |
| Branch | `feat/scenario-a-five-platform-integration-2026-12-14` |
| Why this tip | `6bfa2f6` hardening + prep tooling (worker schedulable check, Batch overlay verification, `--probe-auth`, smoke QoS inspect). Offline **154 OK**. Workload contract unchanged. |

**Ask Natalia:** Confirm `d0a8072` (or a further fast-forward that does **not**
change the workload contract below) as the shared tip before any authorized
live eight-cell. Prefer merging Fast host-probe work **on top of** this tip
without touching image / trace / idle / steps, so VM stratum does not need
re-running solely for Fast.

## Frozen workload contract (must not change)

| Item | Value |
| --- | --- |
| Workload image | `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Steps / cycles / idle | 15 / 4 / 243 s |
| Config path | `benchmark/configs/scenario_a_ghcr_status_api.yaml` |
| Config SHA-256 | `ed4984247ca8f3bb23167cd857a08d90801201853363314abdbca26be508c162` |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| `APPROVE_REPEATS` | **0** (disabled) |

## Scope split

| Stratum | Platforms | Gate |
| --- | --- | --- |
| VM (this prep) | NP, Substrate, AS, OpenSandbox Batch | unbroken 8-cell on shared tip |
| Bare-metal | OpenSandbox Fast | separate; Natalia host FC probes |

## Dec 14 disclosure (still valid)

Batch on CP `virtual-158-28-1` (Burstable) vs NP/Sub/AS on worker
`virtual-158-28-2`. Next joint run requires worker pin for all four platforms
(`placement_preflight --apply-batch-template`).

## Decision pending Natalia ack

- Shared tip: **`d0a8072`** (or agreed fast-forward with identical workload contract)
- No new OAR / no live matrix / no `APPROVE_REPEATS` until explicitly authorized
- Preserve all historical artifacts and `PASS_WITH_BATCH_RETRY`
