# Scenario A — Next live campaign plan (integration tip)

**Branch:** `feat/scenario-a-five-platform-integration-2026-12-14`  
**Do not create a new OAR reservation without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Keep `APPROVE_REPEATS` disabled** (do not set `APPROVE_REPEATS=1`).

Frozen contract (unchanged): GHCR status-API image digest `6103c724…`, trace
`67e2693…`, 15 steps / 4 cycles, idle 243 s. Substrate pin
`90c70ed99d806e449f2061c81c67e1be0adc6e67`.

Use the **controlled matrix runner** for Agent Sandbox and OpenSandbox Batch
validation so acceptance reports, `matrix_report.json`, stratum/validation
gates, and durable `PRESERVE_DIR` copies are always produced. Prefer the matrix
over ad-hoc `benchmark/run.py` CLI cells for campaign evidence.

## Preconditions

1. Clean committed Git SHA on the integration branch (no dirty deploy tree).
2. `benchmark/configs/runtime.env` present locally (gitignored) with OpenSandbox
   API key/domain when Batch is in scope.
3. Durable NFS/frontend `PRESERVE_DIR` writable; matrix refuses runs without it
   (`REQUIRE_PRESERVE=1`).
4. Python **3.14** matching `benchmark/PYTHON_VERSION.txt` (via `uv python`
   if needed). Record `sys.executable` / version in matrix meta.
5. Historical Dec 11/13 four-cell evidence preserved; do not rerun that
   NP/Substrate-only matrix as a substitute for remaining VM-stratum cells.

## VM-stratum live validation (Agent Sandbox + OpenSandbox Batch)

Target after an **authorized** EnOSlib+K8s reservation and deploy. Native Pod
and Substrate already have historical PASS evidence; next authorized live work
extends the **VM stratum** with AS and Batch, then a full eight-cell VM gate.

### Preflight (same reservation)

```bash
export KUBECONFIG=... 
export GIT_SHA=$(git rev-parse HEAD)
export STRATUM_HOST_CLASS=vm
export PRESERVE_DIR=/path/to/nfs/preserve_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE=benchmark/configs/runtime.env
# kubectl get nodes; AS CRDs Ready; OpenSandbox Batch controller Ready;
# CP→worker SSH; one AS create/exec/delete smoke; Batch API health.
```

### Recommended: matrix cells for AS then Batch (acceptance + preserve)

Run as **validation** with `STOP_ON_FAIL=1`, unique `OUT_ROOT`, and required
`PRESERVE_DIR`. Do **not** set `APPROVE_REPEATS`.

```bash
# Agent Sandbox only (2 cells) — generates *.acceptance.json + preserve
STRATUM_HOST_CLASS=vm \
PLATFORMS="agent_sandbox" MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
GIT_SHA=$(git rev-parse HEAD) \
PRESERVE_DIR="$PRESERVE_DIR" \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
  ./benchmark/scripts/run_controlled_matrix.sh validation

# OpenSandbox Batch only (2 cells)
STRATUM_HOST_CLASS=vm \
PLATFORMS="opensandbox_batch" MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
GIT_SHA=$(git rev-parse HEAD) \
PRESERVE_DIR="$PRESERVE_DIR" \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
  ./benchmark/scripts/run_controlled_matrix.sh validation
```

**Stop if:** FAIL/BLOCKED cell, preserve exit 13, idle SDK reconnect, Batch
lifecycle without K8s evidence, or reclaim missing.

Optional smoke before matrix (not a substitute for matrix evidence):

```bash
PYTHONPATH=. python3.14 benchmark/run.py --platform agent_sandbox --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

### Full eight-cell VM stratum validation (after AS+Batch pass)

```bash
STRATUM_HOST_CLASS=vm \
PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
GIT_SHA=$(git rev-parse HEAD) \
PRESERVE_DIR=/path/to/nfs/preserve_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ) \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
  ./benchmark/scripts/run_controlled_matrix.sh validation
# Expect vm_stratum_gate.json + validation_gate.json under OUT_ROOT and PRESERVE_DIR.
```

## Later phases (not this authorization)

### Bare-metal OpenSandbox Fast

Requires separate KVM/Firecracker/XFS environment. Blocked on Natalia’s passive
lifecycle + host Firecracker resource sampling + physical reclaim (reclaim alone
is insufficient for idle acceptance). Use matrix with
`PLATFORMS="opensandbox_fast"` and `STRATUM_HOST_CLASS=bare_metal`.

### Substrate explicit suspend/resume

Mechanism experiment only — separate from native-idle matrix cells.

### Aggregate gate → repeats

Only after VM eight-cell **and** bare-metal two-cell stratum gates PASS with
matching frozen contract. Build `aggregate_campaign_gate.json`. Keep
`APPROVE_REPEATS` disabled until explicitly authorized; repeats must target
exactly one authorized stratum.

## Stop conditions

- Dirty tree under a claimed clean `GIT_SHA`
- Preserve failure or missing primary artifacts
- FAIL / BLOCKED under `STOP_ON_FAIL=1`
- Transport reconnect during OpenSandbox idle
- Mixing VM and bare-metal results into one homogeneous table
- Enabling `APPROVE_REPEATS` without aggregate PASS + explicit authorization
