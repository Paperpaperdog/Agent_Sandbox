# Natalia coordination — shared benchmark freeze (2026-12-14)

**Purpose:** Confirm shared Scenario A workload contract before eight-cell VM
validation on OAR `4385937`.

## Freeze

| Item | Value |
| --- | --- |
| Campaign tip (Agent_Sandbox) | `ea1e753b5021f8848390e56bbdbeb56449c26f88` |
| Branch | `feat/scenario-a-five-platform-integration-2026-12-14` |
| Config | `benchmark/configs/scenario_a_ghcr_status_api.yaml` |
| Config SHA-256 | `ed4984247ca8f3bb23167cd857a08d90801201853363314abdbca26be508c162` |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Steps / cycles / idle | 15 / 4 / 243 s |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| `APPROVE_REPEATS` | **0** (disabled) |

## Alignment check (Natalia branch)

Compared tip against `origin/feat/scenario-a-opensandbox-2026-12-13` (`a144dc2`):
workload `image`, `trace_sha256`, `expected_steps`, cycle ranges, and
`idle_gap_seconds` are **identical**. Integration branch adds `disk: 2Gi` and
OpenSandbox Batch/Fast platform blocks only — does not change the frozen
workload contract.

OpenSandbox measurement interfaces for this campaign remain those documented in
[`scenario_a_opensandbox_natalia_coordination_2026-12-14.md`](../../../scenario_a_opensandbox_natalia_coordination_2026-12-14.md)
(Batch passive idle already live-validated Dec 14). Fast host probes stay out of
scope for this authorization.

## Decision

Proceed with eight-cell VM stratum validation on frozen tip **`ea1e753`** without
modifying the workload contract. No formal repeats.
