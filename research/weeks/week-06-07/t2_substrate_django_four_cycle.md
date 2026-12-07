# T2 — Substrate django-11099 four-cycle (explicit suspend/resume)

**Date:** 7 December 2026  
**Cluster:** OAR `4374535`, CP `10.158.4.1`  
**Label:** `not_digest_verified_path_c_regen_substrate_explicit_suspend_resume`

## Setup

| Item | Value |
| --- | --- |
| Atespace | `scenario-a-sweperf` |
| Actor | `django-11099-pilot` |
| Template | `sweperf-django-11099` (image overridden) |
| Image | `10.158.4.1:5000/scenario-a/sweperf-django-11099@sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985` |
| WorkerPool | `sweperf` (gvisor), raised to 3 CPU / 6Gi so the 2 CPU / 4Gi actor fits |
| Fidelity | `SNAPSHOT_FIDELITY_MEMORY` |

Pinned AR digest still unavailable (403). This run uses the Path C regen image only.

## Result

Proxy: `kubectl-ate proxy actor django-11099-pilot -a scenario-a-sweperf 18081:80`.

| Cycle | Steps | After job `last_completed_step` | Suspend between cycles |
| --- | --- | --- | --- |
| 1 | 1–4 | 4 | yes → SUSPENDED |
| 2 | 5–8 | 8 | yes → SUSPENDED |
| 3 | 9–12 | 12 | yes → SUSPENDED |
| 4 | 13–15 | 15 | (left RUNNING, then suspended for inspection) |

All four execute jobs `COMPLETED`. Replay progress survived each suspend/resume (`last_completed_step` continued: 0→4→8→12→15).

Raw JSON: [`evidence/substrate-django-four-cycle.json`](evidence/substrate-django-four-cycle.json).

## Caveat

Not a digest-verified reproduction of the Scenario A pinned Artifact Registry image. Do not treat timings as protocol-final until Path A/B image access is resolved.
