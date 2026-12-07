# T2 / Native Pod — continuous four-cycle (Path C regen image)

**Date:** 7 December 2026  
**Cluster:** OAR `4374535`, CP `10.158.4.1`  
**Label:** `not_digest_verified_path_c_regen_continuous_four_cycle`

## Image (not the pinned AR digest)

| Field | Value |
| --- | --- |
| Local image | `10.158.4.1:5000/scenario-a/sweperf-django-11099@sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985` |
| Build | Path C from public traj + `generate.py` Dockerfile on CP |
| Trace SHA-256 | `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68` |
| Pinned AR digest | still **403** without IAM — not used |

## Run

Pod `scenario-a/sweperf-regen-c1` via `NativePodAdapter` (port-forward transport).

| Cycle | Steps | Job | Status | `execution_duration_ms` |
| --- | --- | --- | --- | --- |
| 1 | 1–4 | `a0f4c33d-7468-444c-8ca6-3aa407bf12be` | COMPLETED | 1126.5 |
| 2 | 5–8 | `76aa2b8a-3392-473a-85a5-a295aba6729b` | COMPLETED | 1035.89 |
| 3 | 9–12 | `dc3ae81a-b48d-435e-b181-d213d10d5b6f` | COMPLETED | 773.93 |
| 4 | 13–15 | `fffba4d9-e791-473d-b7e5-890eda1a4627` | COMPLETED | 1135.56 |

Final `/health`: `last_completed_step=15`, `total_steps=15`.

After cycle 4, workspace retains `django/contrib/auth/validators.py` with `\A` / `\Z` (helper scripts removed by cleanup steps). Raw JSON: [`evidence/native-pod-four-cycle.json`](evidence/native-pod-four-cycle.json).

## What this is / is not

- **Is:** continuous four-cycle Native Pod reference on this Grid'5000 reservation using a regen image.
- **Is not:** digest-verified reproduction of `us-docker.pkg.dev/.../sweperf@sha256:7e4baaf6...`, and not Substrate Actor explicit suspend/resume yet.
