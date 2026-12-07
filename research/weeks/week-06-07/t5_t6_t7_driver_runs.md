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
| Cluster deploy logs | Partial under `cluster-logs/` / `evidence/` |

Ephemeral CP `10.158.4.1` / OAR `4374535` hit walltime at **13:08 CET** and entered Error; live result directories that were only on the CP may be lost unless copied below.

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

## Live Common Driver execution (before walltime)

| Run | Platform | Mode | Outcome | Notes |
| --- | --- | --- | --- | --- |
| `native_pod_reference_regen` | Native Pod | reference | **FAILED** C1 | Concurrent Terminating pods; missing `edit_file.py` (infra race). Preserved as failure evidence on CP (not copied). |
| `native_pod_reference_regen2` | Native Pod | reference | **PASSED** | 4 verifies, cleanup OK. Console summary captured in agent log; CP copy pending walltime loss. |
| `substrate_reference_regen` | Substrate | reference | **FAILED** | Proxy `/health` 404 timing. |
| `substrate_reference_regen2` | Substrate | reference | **FAILED** | runsc workspace empty (SSH/capture bug). |
| `substrate_reference_regen3` | Substrate | reference | **PASSED** | Full cumulative verifies via runsc. |
| `native_pod_idle_regen` | Native Pod | idle 243×3 | **STARTED** then host died | Walltime ended mid-run; treat as incomplete. |
| Substrate idle | Substrate | idle 243×3 | **NOT RUN** | Blocked by reservation end. |

## Idle / probe audit

- Native Pod Scenario A pods: **no** kubelet readinessProbe (avoids `/health` polls during idle).
- Driver calls `pause_transport` before idle and `resume_transport` after (drops port-forward / kubectl-ate proxy).
- Substrate wakeupProbe still exists on ActorTemplate (platform native); documented as distinct from client-side polling.

## Next on a new reservation

1. `docker load` from archived OCI tar into the new local registry (or rebuild Path C).
2. Re-run `native_pod` + `substrate` **idle** modes; retain failures.
3. Copy full `results/` trees off CP before walltime.
4. Keep AR IAM ask open for digest verification.
