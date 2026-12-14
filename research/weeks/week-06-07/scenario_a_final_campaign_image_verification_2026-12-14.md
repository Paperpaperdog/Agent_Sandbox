# Final campaign image verification — `12fbe34d…` (+netcat)

**Date:** 2026-12-14  
**Unified OCI image (index digest):**
`ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52`

## Derivation from previous pin

| Field | Value |
| --- | --- |
| Parent (historical VM pin) | `…@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b` |
| Dockerfile | [`benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc`](../../../benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc) |
| Diff vs parent | `FROM 6103c724…` then `apt-get install netcat-openbsd` only |
| Why | OpenSandbox FSB builder `release-1.2.0` guest init requires `nc` (`SANDBOX_STARTUP_FAILED nc_missing` on parent) |

## Registry / image inspection (not a live workload)

Anonymous GHCR pull token + manifest/blob fetch on the integration host
(2026-12-14). Distinguishes **published OCI identity** from live cell validation.

| Check | Result |
| --- | --- |
| Index digest `12fbe34d…` reachable | yes (`application/vnd.oci.image.index.v1+json`) |
| linux/amd64 platform manifest | `sha256:18471e60e5192850545f43c0d6c9ed260b1164c37bcf8e56601d1c1469dcd05e` |
| Config blob | `sha256:fb0f1b0ffe9712000d6150930af652f733985b004a2c08bf32d0327b16731a4a` |
| Entrypoint / Cmd | `["python3","/status_api_shim.py"]` / `["/trace.json"]` |
| WorkingDir | `/testbed/` |
| Layer relation to parent | parent 15 layers + **exactly one** new layer `sha256:767359740eac4a1297679b87ea050fbf945788427f8ac3bbf4653253859df657` |
| New layer contents | `netcat-openbsd` (`usr/bin/nc.openbsd`, `usr/bin/nc` alternative) |
| `/trace.json` blob SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| `/status_api_shim.py` present | yes (layer `sha256:bd0e52ae3038d496…`) |
| Final history step | `apt-get install … netcat-openbsd` |

Parent `6103c724…` registry inspect: same Entrypoint/Cmd/WorkingDir; 15 layers;
no netcat layer; config `sha256:cea908d406a2c2de…`.

## Live workload validation (separate from registry inspect)

| Evidence | Result |
| --- | --- |
| Fast bare-metal preserve `preserve_fast_bm_20261214T164926Z` | 2/2 PASS; runtime `trace_sha256_verify` actual=`67e2693…`; image digest `12fbe34d…`; shim argv `python3 /status_api_shim.py /trace.json` |
| Cumulative / Django verification | acceptance `trace_sha256_verify: 1`; host Firecracker accounting boundary recorded |
| VM stratum on `12fbe34d…` | **not yet run** (eight-cell commands prepared; no OAR/live until authorized) |

## Unchanged contract fields (vs historical `scenario_a_ghcr_status_api.yaml`)

| Field | Value |
| --- | --- |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Replay | `python3 /status_api_shim.py /trace.json`, 15 steps, cycles 1–4 / 5–8 / 9–12 / 13–15 |
| Idle | three × 243 s native-idle windows |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` |
| Provenance label | `ghcr_public_rebuilt_status_api_fast_nc_v1` |
| Cumulative verification | host + in-sandbox Django validator semantics unchanged |

## Versioned config

| Item | Value |
| --- | --- |
| Shared final config | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Fast `use_server_proxy` | **`true`** (port-forward to `localhost:8080`; matches live `/v1/.../proxy/<port>/` traffic) |
| Previous config SHA (temp Fast live / pre-proxy-YAML) | `2f6afb3e…` (image+provenance only; proxy was env-only) |
| Historical config (preserved) | `benchmark/configs/scenario_a_ghcr_status_api.yaml` (`ed498424…`, image `6103c724…`) |
