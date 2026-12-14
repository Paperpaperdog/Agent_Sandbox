# Scenario A — Next live campaign plan (post AS/Batch PASS)

**Branch:** `feat/scenario-a-five-platform-integration-2026-12-14`  
**Do not create a new OAR reservation without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Keep `APPROVE_REPEATS` disabled** (do not set `APPROVE_REPEATS=1`).  
**Do not modify the frozen workload contract** (image / trace / 15 steps / 243 s idle).

Frozen contract (unchanged): GHCR status-API image digest `6103c724…`, trace
`67e2693…`, 15 steps / 4 cycles, idle 243 s. Substrate pin
`90c70ed99d806e449f2061c81c67e1be0adc6e67`.

## Completed (do not re-authorize as substitute for eight-cell)

| Campaign | Cells | Result |
| --- | --- | --- |
| Dec 11 / 13 | NP + Substrate × ref/idle | PASS (historical) |
| Dec 14 OAR `4385937` | AS + Batch × ref/idle | PASS after OS capacity relief |

Analysis:
[`scenario_a_as_batch_validation_analysis_2026-12-14.md`](scenario_a_as_batch_validation_analysis_2026-12-14.md).

## Clean SHA precondition (required before any further live matrix)

1. Commit tip includes: node-list truncate, Batch API-key `re.sub` fix, OpenSandbox
   capacity-relief defaults in `install-batch.sh`, capacity preflight + tests,
   Dec 14 preserve mirror + analysis docs.
2. Working tree clean for claimed `GIT_SHA` (no dirty deploy tree under that SHA).
3. `benchmark/configs/runtime.env` present (gitignored) with OpenSandbox API key.
4. Durable `PRESERVE_DIR` on NFS/frontend; `REQUIRE_PRESERVE=1`.
5. Python 3.14 per `benchmark/PYTHON_VERSION.txt`.

## OAR `4385937` reuse (optional, authorization required)

At ~15:40 CET on 2026-12-14: **Running**, ~6.3h walltime remaining, nodes Ready,
OS relief still applied, capacity preflight free ≈14.5 GiB. Suitable for an
authorized eight-cell **only if** Substrate is installed/pinned and the tip is
clean before start. Prefer releasing and using a fresh reservation if walltime
risk is high. **Do not start without explicit authorization.**

## Exact eight-cell VM stratum execution plan

Target platforms: `native_pod`, `substrate`, `agent_sandbox`, `opensandbox_batch`
× modes `reference`, `idle` (8 cells). `STRATUM_HOST_CLASS=vm`.
`STOP_ON_FAIL=1`. **No** `APPROVE_REPEATS`.

### 1) Preflight (same reservation)

```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
export GIT_SHA=$(git rev-parse HEAD)   # must match clean tip
export STRATUM_HOST_CLASS=vm
export PRESERVE_DIR=/path/to/nfs/preserve_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE=benchmark/configs/runtime.env
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml

# Nodes Ready; CP→worker SSH; cgroup v2
kubectl get nodes -o wide

# OpenSandbox capacity (fail closed if worker free < 4Gi+512Mi)
PYTHONPATH=. python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi

# Confirm OS relief posture
kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway opensandbox-server \
  -o custom-columns=NAME:.metadata.name,REPLICAS:.spec.replicas,REQ:.spec.template.spec.containers[0].resources.requests

# Pre-pull frozen image on worker; AS CRDs Ready; Batch API health via port-forward
# Substrate: deploy + pin SUBSTRATE_EXPECTED_COMMIT=90c70ed… ; Counter lifecycle smoke
```

### 2) Single eight-cell matrix

```bash
STRATUM_HOST_CLASS=vm \
PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
APPROVE_REPEATS=0 \
GIT_SHA=$(git rev-parse HEAD) \
PRESERVE_DIR="$PRESERVE_DIR" \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
OUT_ROOT=results/scenario_a_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ) \
  ./benchmark/scripts/run_controlled_matrix.sh validation
```

Expect under `OUT_ROOT` and `PRESERVE_DIR`: eight `*.acceptance.json`,
`validation_gate.json`, `vm_stratum_gate.json` (or stratum gate artifact per
current gate.py), full `events.jsonl` / `run_meta.json` per cell.

### 3) Stop conditions

- Dirty tree under claimed `GIT_SHA`
- Capacity preflight fail / OS control-plane back to 4Gi×N defaults
- Preserve failure (exit 13) or missing primary artifacts
- FAIL / BLOCKED under `STOP_ON_FAIL=1`
- Transport reconnect during OpenSandbox idle
- Mixing VM and bare-metal results into one homogeneous table
- Enabling `APPROVE_REPEATS` without aggregate PASS + explicit authorization

## Later phases (not authorized by this document)

### Bare-metal OpenSandbox Fast

Requires separate KVM/Firecracker/XFS environment. Blocked on Natalia’s host
Firecracker resource sampling + physical reclaim. Use matrix with
`PLATFORMS="opensandbox_fast"` and `STRATUM_HOST_CLASS=bare_metal`.

### Substrate explicit suspend/resume

Mechanism experiment only — separate from native-idle matrix cells.

### Aggregate gate → repeats

Only after VM eight-cell **and** bare-metal two-cell stratum gates PASS with
matching frozen contract. Build `aggregate_campaign_gate.json`. Keep
`APPROVE_REPEATS` disabled until explicitly authorized.
