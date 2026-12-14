# Scenario A — Next unbroken eight-cell validation plan

**Branch:** `feat/scenario-a-five-platform-integration-2026-12-14`  
**Do not create a new OAR reservation without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Keep `APPROVE_REPEATS` disabled** (do not set `APPROVE_REPEATS=1`).  
**Do not modify the frozen workload contract** (image / trace / 15 steps / 243 s idle).  
**Do not retroactively mark** the failed `…T150902Z` `vm_stratum_gate` as PASS.

Frozen contract (unchanged): GHCR status-API image digest `6103c724…`, trace
`67e2693…`, 15 steps / 4 cycles, idle 243 s. Substrate pin
`90c70ed99d806e449f2061c81c67e1be0adc6e67`.

## Completed (historical — preserve)

| Campaign | Cells | Result |
| --- | --- | --- |
| Dec 11 / 13 | NP + Substrate × ref/idle | PASS |
| Dec 14 OAR `4385937` AS+Batch | AS + Batch × ref/idle | PASS after OS capacity relief |
| Dec 14 eight-cell tip `ea1e753` | 8/8 across two stamps | **`PASS_WITH_BATCH_RETRY`** (original `vm_stratum_gate` false) |

Analysis:
[`scenario_a_vm_eight_cell_analysis_2026-12-14.md`](scenario_a_vm_eight_cell_analysis_2026-12-14.md).

## Why a new unbroken eight-cell is required

1. Mid-campaign empty `OPEN_SANDBOX_API_KEY=` from `runtime.env` scrub → Batch
   FAIL then authorized retry (not a single-stamp gate).
2. Batch pods on **control-plane** (`virtual-158-28-1`, Burstable) vs NP/Sub/AS
   on **worker** (`virtual-158-28-2`) — placement/QoS confound for latency and
   resource integrals.
3. Hardening now in tree: runtime.env cannot override `GIT_SHA` /
   `APPROVE_REPEATS`; credential + placement preflight; worker `nodeSelector`
   for all four platforms; Batch template overlay without `tolerations:
   Exists`; Batch `resource_requests` = limits (Guaranteed).

## Clean SHA precondition (required before any further live matrix)

1. Tip includes placement + runtime.env hardening and offline suite green.
2. Working tree clean for claimed `GIT_SHA`.
3. `benchmark/configs/runtime.env` present (gitignored) with **non-empty**
   OpenSandbox API key + domain (matrix refuses empty).
4. Durable `PRESERVE_DIR` on NFS/frontend; `REQUIRE_PRESERVE=1`.
5. Python 3.14 per `benchmark/PYTHON_VERSION.txt`.
6. Natalia freeze note agrees on shared tip SHA + unchanged workload contract.

## Exact unbroken eight-cell execution plan (authorization required)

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
# Optional pin; default = first Ready non-control-plane node
# export SCENARIO_A_WORKLOAD_NODE=virtual-XXX-Y-2

kubectl get nodes -o wide

PYTHONPATH=. python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi

# Credentials + worker selection + Batch template overlay (no Exists toleration)
PYTHONPATH=. python3 benchmark/scripts/placement_preflight.py --kubectl \
  --platforms "native_pod substrate agent_sandbox opensandbox_batch" \
  --apply-batch-template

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
`validation_gate.json`, `vm_stratum_gate.json` with **gate_pass true**, and
per-cell `expected_node` / observed node equal to the intended worker.

### 3) Stop conditions

- Dirty tree under claimed `GIT_SHA`
- Empty OpenSandbox credentials / `runtime.env` orchestration-key rejection
- Capacity or placement preflight fail / Batch still on control-plane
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
