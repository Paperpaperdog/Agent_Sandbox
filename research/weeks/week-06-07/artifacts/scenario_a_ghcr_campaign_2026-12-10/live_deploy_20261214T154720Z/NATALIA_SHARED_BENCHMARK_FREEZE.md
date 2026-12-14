# Natalia coordination — shared benchmark freeze (post Dec 14 eight-cell)

**Purpose:** Reconfirm the shared Scenario A workload contract before the next
**unbroken** eight-cell VM validation. Historical stamp `ea1e753` /
`PASS_WITH_BATCH_RETRY` is preserved; do not rewrite its gate.

## Freeze (unchanged workload contract)

| Item | Value |
| --- | --- |
| Workload image | `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Steps / cycles / idle | 15 / 4 / 243 s |
| Config path | `benchmark/configs/scenario_a_ghcr_status_api.yaml` |
| Config SHA-256 | `ed4984247ca8f3bb23167cd857a08d90801201853363314abdbca26be508c162` |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| `APPROVE_REPEATS` | **0** (disabled) |

Integration tip after placement/env hardening supersedes `ea1e753` for **code**
only. The frozen image / trace / idle / steps must stay identical; coordinate
the final shared tip SHA with Natalia once this hardening lands on
`feat/scenario-a-five-platform-integration-2026-12-14`.

## Alignment check (Natalia branch)

Workload `image`, `trace_sha256`, `expected_steps`, cycle ranges, and
`idle_gap_seconds` remain the shared contract documented in
[`scenario_a_opensandbox_natalia_coordination_2026-12-14.md`](../../../scenario_a_opensandbox_natalia_coordination_2026-12-14.md).
OpenSandbox Batch passive idle + host accounting boundaries unchanged. Fast
host probes stay bare-metal / out of VM eight-cell scope.

## Dec 14 disclosure for Natalia

Batch cells on OAR `4385937` ran on control-plane `virtual-158-28-1` (Burstable)
while NP/Sub/AS ran on worker `virtual-158-28-2`. Next joint validation requires
worker-pinned placement for all four platforms (see measurement contract).

## Decision

Keep historical `PASS_WITH_BATCH_RETRY` evidence as-is. Next live eight-cell
needs a clean tip with runtime.env + placement hardening, placement/credential
preflight, and explicit authorization — no new OAR and no `APPROVE_REPEATS`
until authorized.
