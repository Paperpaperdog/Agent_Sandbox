# Final campaign image verification — `12fbe34d…` (+netcat)

**Date:** 2026-12-14  
**Proposed unified OCI image:**
`ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52`

## Derivation from previous pin

| Field | Value |
| --- | --- |
| Parent (previous frozen) | `…@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b` |
| Dockerfile | [`benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc`](../../../benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc) |
| Diff vs parent | `FROM 6103c724…` then `apt-get install netcat-openbsd` only |
| Why | OpenSandbox FSB builder `release-1.2.0` guest init requires `nc` (`SANDBOX_STARTUP_FAILED nc_missing` on parent) |

## Unchanged contract fields (vs `scenario_a_ghcr_status_api.yaml`)

| Field | Value |
| --- | --- |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Replay | `python3 /status_api_shim.py /trace.json`, 15 steps, cycles 1–4 / 5–8 / 9–12 / 13–15 |
| Idle | three × 243 s native-idle windows |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` |
| Cumulative verification | host + in-sandbox Django validator semantics unchanged |

Live Fast bare-metal cells on OAR `4386202` verified the same trace SHA at runtime
(`preserve_fast_bm_20261214T164926Z`).

## Versioned config

| Item | Value |
| --- | --- |
| New config (proposed final) | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `2f6afb3ee7b5f3ce241b7e431bb51a8c1aa523d77f049872ecfe46bf7f34e8a6` |
| Matches Natalia Fast live temp config | yes (exact bytes = prior frozen YAML with image + `provenance_label` swapped) |
| Previous frozen config (preserved) | `benchmark/configs/scenario_a_ghcr_status_api.yaml` (`ed498424…`, image `6103c724…`) |

## Offline note

Registry layer pull was not required for derivation proof: the Dockerfile
`FROM` pin is explicit. Runtime trace identity was already confirmed on the
Fast live preserve. VM stratum has not yet re-run on `12fbe34d…`.
