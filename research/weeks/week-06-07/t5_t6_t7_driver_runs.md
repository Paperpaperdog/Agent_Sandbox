# Driver / adapter runs (regen image) — 7 December 2026

**Label:** `not_digest_verified_path_c_regen_from_public_traj`  
**Canonical AR digest:** still inaccessible (IAM). Do **not** treat these as digest-equivalent.

## P0 preservation (frennes home)

Archive: `artifacts/sweperf-regen-20261207/`

| Item | Status |
| --- | --- |
| OCI tar `image/sweperf-django-11099-regen-traj.tar` | Saved (~2.8G); SHA-256 in `provenance/oci-tar.sha256` |
| Dockerfile / traj / regenerated trace | Under `sources/` |
| Provenance MANIFEST | Separates canonical pin vs regen digest |
| Cluster deploy logs | Under `cluster-logs/reservation-4374845/` |
| Idle pilot results | Under `results/native_pod_idle_regen/` and `results/substrate_idle_regen/` |

## Config separation

| File | Role |
| --- | --- |
| `benchmark/configs/scenario_a.yaml` | Canonical **pinned** AR image (unchanged) |
| `benchmark/configs/scenario_a_regen.yaml` | Path C regen workload; explicit `not_digest_verified` |

`benchmark/run.py --workload-variant regen|pinned` refuses silent cross-substitution.

## Code landed

- Full `benchmark/adapters/substrate.py` (create/resume/proxy/replay/runsc workspace/delete)
- Native Pod: readiness probe **off** by default; `pause_transport` / `resume_transport` for idle
- Driver phase timestamps (`*_begin`/`*_end`), resource samples, transport pause during idle
- Verifier: functional regex check + positive/negative controls

## Live Common Driver execution

### Reservation OAR `4374535` (walltime ended 13:08 CET)

| Run | Platform | Mode | Outcome | Notes |
| --- | --- | --- | --- | --- |
| `native_pod_reference_regen` | Native Pod | reference | **FAILED** C1 | Concurrent Terminating pods; missing `edit_file.py` (infra race). |
| `native_pod_reference_regen2` | Native Pod | reference | **PASSED** | 4 verifies, cleanup OK. |
| `substrate_reference_regen` | Substrate | reference | **FAILED** | Proxy `/health` 404 timing. |
| `substrate_reference_regen2` | Substrate | reference | **FAILED** | runsc workspace empty (SSH/capture bug). |
| `substrate_reference_regen3` | Substrate | reference | **PASSED** | Full cumulative verifies via runsc. |
| `native_pod_idle_regen` (first attempt) | Native Pod | idle 243×3 | **INCOMPLETE** | Walltime killed host mid-run. |
| Substrate idle (first attempt) | Substrate | idle 243×3 | **NOT RUN** | Blocked by reservation end. |

### Reservation OAR `4374845` (paradoxe-46 / CP `10.158.4.1`, 4h walltime)

Image: `10.158.4.1:5000/scenario-a/sweperf-django-11099@sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985` (reloaded from archived OCI tar).

| Run | Platform | Mode | Outcome | Notes |
| --- | --- | --- | --- | --- |
| `native_pod_idle_regen` | Native Pod | idle 243×3 | **PASSED** | `run_id=4c33ff8cf8de`; 3×~243.003 s measured idle; post-idle V1–V3 rechecks OK; C4 OK. |
| `substrate_idle_regen` | Substrate | idle 243×3 | **PASSED** | `run_id=f8b31c38133f`; 3×~243.00 s measured idle; post-idle V1–V3 rechecks OK; C4 OK. |

Preserved under `artifacts/sweperf-regen-20261207/results/`.

## Idle / probe audit

- Native Pod Scenario A pods: **no** kubelet readinessProbe (avoids `/health` polls during idle).
- Driver calls `pause_transport` before idle and `resume_transport` after (drops port-forward / kubectl-ate proxy).
- Substrate wakeupProbe still exists on ActorTemplate (platform native); documented as distinct from client-side polling.

## Deploy notes (4374845)

- Worker kubelet install: single-string SSH install (fixes missing operand).
- `config.env` must include `ATENET_DATAPLANE`, `VERIFY_ACTOR_NAME`, `VERIFY_PROXY_PORT` (defaults now applied in `lib.sh` if omitted).
- Counter lifecycle verify passed after those keys were present.

## Still open

1. Keep AR IAM ask open for digest verification of the pinned image.
2. Optional analysis of lifecycle/resource samples from idle pilots (Metrics API was unavailable on this EnOSlib cluster).
