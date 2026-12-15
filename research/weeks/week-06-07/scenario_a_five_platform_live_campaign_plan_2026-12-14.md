# Scenario A — Final five-platform campaign plan (freeze)

**Shared Git SHA (content tip):** `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8`  
**Prior tip:** `55a10e0…` (Fast proxy YAML freeze; Substrate WorkerPool bump).  
**Includes:** Natalia `fd001a9` (Fast host probes + bare-metal PASS) + docs +
final configuration freeze + WorkerPool `template.nodeSelector` fix on
`feat/scenario-a-five-platform-integration-2026-12-14`.

**Natalia freeze:**
[`NATALIA_SHARED_BENCHMARK_FREEZE.md`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T154720Z/NATALIA_SHARED_BENCHMARK_FREEZE.md)  
**Image verification:**
[`scenario_a_final_campaign_image_verification_2026-12-14.md`](scenario_a_final_campaign_image_verification_2026-12-14.md)

**Do not create a new OAR without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Keep `APPROVE_REPEATS` disabled.**  
**Do not launch additional isolated pilot campaigns** — all five platforms already
have individual live validation evidence.  
Preserve historical PASS / FAIL / **`PASS_WITH_BATCH_RETRY`** evidence. Do not
retroactively mark the failed `…T150902Z` `vm_stratum_gate` as PASS.

## Frozen unified workload

| Field | Value |
| --- | --- |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d…` (+netcat; `FROM 6103c724…`) |
| Provenance label | `ghcr_public_rebuilt_status_api_fast_nc_v1` |
| Config | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Fast `use_server_proxy` | `true` (Batch `false`) |
| Trace / steps / idle / resources | `67e2693…` / 15 / 243 s / `2`+`4Gi`+`2Gi` (unchanged) |
| Prior config preserved | `scenario_a_ghcr_status_api.yaml` (`ed498424…`, image `6103c724…`) |
| Python | CPython **3.14.11** + `benchmark/requirements.txt` (`2c6f964f…`, `opensandbox==1.3.0`) |

## Aggregate status (offline equivalence PASS)

1. ~~**VM eight-cell on content tip `44228aa` + `12fbe34d…`:**~~ **DONE
   (2026-12-14, OAR `4386406`, matrix `20261214T215125Z`)** — **8/8 PASS**,
   `vm_stratum_gate.json` `gate_pass: true`, worker-pinned. Analysis:
   [`scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md`](scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md).
2. ~~**Fast bare-metal clean-SHA 2-cell on `55a10e0`:**~~ **DONE (2026-12-14, OAR `4386453`, `paradoxe-41`)** — **2/2 PASS**, CPython `3.14.11`, `opensandbox==1.3.0`, exact `git_sha=55a10e0…` and `config_sha256=9d490e45…`; preserved at [`preserve_fast_bm_frozen_20261214T180803Z/`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/) (`bare_metal_stratum_gate.json` `gate_pass: true`, `stratum_complete: true`). Do not rewrite.
3. ~~**Cross-stratum `git_sha` mismatch under exact-SHA policy:**~~ **RESOLVED offline (2026-12-15)** via Natalia-approved stratum-specific code equivalence (`scenario_a_stratum_code_equivalence_v1`). Aggregate PASS at [`aggregate_offline_20261215/aggregate_campaign_gate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json) (`schema=scenario_a_aggregate_campaign_gate_v1_equivalence`). Original stratum gates preserved byte-for-byte. **`APPROVE_REPEATS` remains disabled** until separate formal authorization.

Do **not** relax aggregate gate requirements to mix historical configs. Exact-SHA aggregates remain the default when both strata share one tip.

## Stratum separation

| Stratum | Platforms | Status |
| --- | --- | --- |
| VM | NP, Substrate, AS, Batch | **DONE on `44228aa` (`8/8 PASS`, OAR `4386406`, `20261214T215125Z`)** — `vm_stratum_gate.json` `gate_pass: true` |
| Bare-metal | Fast | **DONE on `55a10e0` (`2/2 PASS`, OAR `4386453`)** — `preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json` (`gate_pass: true`) |

## Final VM validation — exact commands (authorization required)

```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
export GIT_SHA=$(git rev-parse HEAD)   # must equal frozen shared tip
export STRATUM_HOST_CLASS=vm
export SCENARIO_A_WORKLOAD_NODE  # set to Ready non-CP worker, or leave unset to auto-pick
export PRESERVE_DIR=/path/to/nfs/preserve_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE=benchmark/configs/runtime.env
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml

# 1) Capacity
PYTHONPATH=. python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi

# 2) Worker schedulable + Batch template overlay + OpenSandbox auth
PYTHONPATH=. python3 benchmark/scripts/placement_preflight.py --kubectl \
  --platforms "native_pod substrate agent_sandbox opensandbox_batch" \
  --apply-batch-template \
  --probe-auth

# 3) Platform smokes (authorized only): after each smoke pod, inspect placement/QoS
# PYTHONPATH=. python3 benchmark/scripts/workload_smoke_inspect.py --kubectl \
#   --namespace <ns> --pod <name> --expected-node "$SCENARIO_A_WORKLOAD_NODE" \
#   --platform <native_pod|substrate|agent_sandbox|opensandbox_batch>
# Require: placement_ok, qos=Guaranteed (or documented exception), no Exists toleration on Batch

# 4) Pre-pull unified image on worker; Substrate pin 90c70ed…; AS CRDs Ready

# 5) Single unbroken eight-cell
STRATUM_HOST_CLASS=vm \
PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
APPROVE_REPEATS=0 \
GIT_SHA=$(git rev-parse HEAD) \
SCENARIO_A_WORKLOAD_NODE="${SCENARIO_A_WORKLOAD_NODE:-}" \
PRESERVE_DIR="$PRESERVE_DIR" \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml \
OUT_ROOT=results/scenario_a_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ) \
  ./benchmark/scripts/run_controlled_matrix.sh validation
```

Expect: eight PASS cells; `vm_stratum_gate.json` with `gate_pass: true`;
`image`/`config_sha256`/`git_sha` matching the freeze; every cell on the intended
worker; durable preserve.

### Stop conditions

- Natalia shared freeze not confirmed / dirty tree / tip ≠ agreed SHA
- Worker not Ready/schedulable; Batch overlay or auth probe fail
- Smoke shows CP placement / Exists toleration / unexpected Burstable QoS
- Preserve failure; FAIL/BLOCKED under `STOP_ON_FAIL=1`
- Mixing strata or enabling `APPROVE_REPEATS` without aggregate PASS + authorization

## Later

- ~~Clean-SHA bare-metal Fast 2-cell on the same tip/config/image~~ **done** (`preserve_fast_bm_frozen_20261214T180803Z/`)
- Build `aggregate_campaign_gate.json` once the frozen 8-cell VM `vm_stratum_gate.json` PASS lands with identical provenance to the bare-metal gate (coordinate `git_sha`: Fast recorded `55a10e0`; VM content tip is now `44228aa` / `9d490e45…` / `12fbe34d…`)
- Formal repeats only after aggregate PASS + explicit authorization
