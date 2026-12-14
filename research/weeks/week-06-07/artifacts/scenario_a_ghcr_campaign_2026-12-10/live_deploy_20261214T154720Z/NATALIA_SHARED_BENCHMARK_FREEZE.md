# Natalia coordination — final shared Scenario A campaign freeze

**Purpose:** Freeze a common Git SHA, OCI image, config SHA, and Python env for
cross-stratum aggregate gating. Historical evidence is preserved; do not rewrite
gates.

## Proposed shared freeze (coordinate confirmation)

| Item | Proposed value |
| --- | --- |
| **Code tip (after this prep commit)** | current HEAD on `feat/scenario-a-five-platform-integration-2026-12-14` (must include Natalia `fd001a9` Fast host probes + Bingrui placement/env hardening) |
| Integration ancestor (Natalia Fast) | `fd001a9af8959451aed17bfdee5a7fd5bdb3286d` |
| Docs ancestor | `9a1378dd813aa5e67627a8291f032545f69b2fe9` |
| **Workload image** | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52` |
| Parent image (historical VM pin) | `…@sha256:6103c724…` (preserved; Dockerfile `FROM` only adds `netcat-openbsd`) |
| **Config** | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| **Config SHA-256** | `2f6afb3ee7b5f3ce241b7e431bb51a8c1aa523d77f049872ecfe46bf7f34e8a6` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Steps / cycles / idle | 15 / 4 / 243 s |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| Python | CPython **3.14.11** + `benchmark/requirements.txt` |
| `APPROVE_REPEATS` | **0** |

Image verification:
[`scenario_a_final_campaign_image_verification_2026-12-14.md`](../../../scenario_a_final_campaign_image_verification_2026-12-14.md).

## Historical configs / evidence (do not delete)

| Artifact | Notes |
| --- | --- |
| `benchmark/configs/scenario_a_ghcr_status_api.yaml` (`ed498424…`, image `6103c724…`) | Prior VM freeze; keep |
| VM eight-cell tip `ea1e753` | **`PASS_WITH_BATCH_RETRY`**; original `vm_stratum_gate` false |
| Fast bare-metal `preserve_fast_bm_20261214T164926Z` | 2/2 PASS; `bare_metal_stratum_gate` true; recorded `git_sha=ea1e753` (pre-commit) + temp config path |

## Strata remain separate

| Stratum | Platforms | Gate schema |
| --- | --- | --- |
| VM | NP, Substrate, AS, Batch | `scenario_a_stratum_validation_gate_v1` (`stratum=vm`) |
| Bare-metal | OpenSandbox Fast | `scenario_a_stratum_validation_gate_v1` (`stratum=bare_metal`) |

Aggregate gate (`scenario_a_aggregate_campaign_gate_v1`) requires **identical**
committed `git_sha`, image digest, `config_sha256`, trace, idle, and verification
semantics across both stratum gates. Do **not** relax aggregate requirements to
accept historical `6103c724…` VM cells vs `12fbe34d…` Fast cells, or pre-commit
`ea1e753` Fast SHA.

## Ask Natalia

1. Confirm unified image `12fbe34d…` + config `scenario_a_ghcr_status_api_fast_nc_v1.yaml`
   (`2f6afb3e…`) for both strata.
2. Confirm the post-prep committed tip as the shared `GIT_SHA`.
3. Plan a **clean-SHA** bare-metal 2-cell re-validation on that tip/config (historical
   Fast PASS used pre-commit `ea1e753` — insufficient alone for aggregate).
4. Keep Fast host accounting boundary
   `opensandbox_fast_host_firecracker_process` — do not pool with VM pod cgroups.

## Decision pending ack

- No new OAR / no live matrix / no `APPROVE_REPEATS` until explicitly authorized.
- Preserve all PASS / FAIL / `PASS_WITH_BATCH_RETRY` evidence.
