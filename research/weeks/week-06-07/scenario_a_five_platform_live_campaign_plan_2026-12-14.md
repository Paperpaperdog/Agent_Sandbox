# Scenario A — Next live campaign plan (integration tip)

**Branch:** `feat/scenario-a-five-platform-integration-2026-12-14`  
**Do not create a new OAR reservation without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Do not set `APPROVE_REPEATS=1` until the aggregate gate passes.**

Frozen contract: GHCR status-API image digest `6103c724…`, trace `67e2693…`, 15 steps / 4 cycles, idle 243 s. Substrate pin `90c70ed99d806e449f2061c81c67e1be0adc6e67`.

## Preconditions

1. Clean committed Git SHA on the integration branch (no dirty deploy tree).
2. `benchmark/configs/runtime.env` present locally (gitignored) with OpenSandbox API key/domain and Fast template id when needed.
3. Durable NFS/frontend `PRESERVE_DIR` writable; matrix refuses runs without it.
4. Matching Python environment for the lock (`PYTHON_VERSION.txt`); record actual `sys.executable` / version in matrix meta.
5. Historical Dec 11/13 four-cell evidence preserved; do not rerun that NP/Substrate-only matrix as the next “validation” substitute for five-platform strata.

## Phase order

### 1) Agent Sandbox — VM stratum smoke → reference → idle

```bash
# After authorized EnOSlib+K8s deploy and kubeconfig export:
export KUBECONFIG=... GIT_SHA=$(git rev-parse HEAD)
export PRESERVE_DIR=/path/to/nfs/preserve_$(date -u +%Y%m%dT%H%M%SZ)
export STRATUM_HOST_CLASS=vm
# Preflight: kubectl get nodes; Agent Sandbox CRDs/pods Ready; one create/exec/delete smoke.
PYTHONPATH=. python3 benchmark/run.py --platform agent_sandbox --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
PYTHONPATH=. python3 benchmark/run.py --platform agent_sandbox --mode idle \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

**Stop if:** acquire/transport FAIL, reclaim BLOCKED, or preserve fails.

### 2) OpenSandbox Batch — VM stratum smoke → reference → idle

```bash
# runtime.env: OPEN_SANDBOX_API_KEY, OPEN_SANDBOX_DOMAIN
# Confirm Batch controller Ready; pod-cgroup SSH from CP works.
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_batch --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_batch --mode idle \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

**Stop if:** idle monitoring reconnects transport, guest metrics used without pod-cgroup note, or reclaim evidence missing.

### 3) OpenSandbox Fast — bare-metal template → reference → idle

Requires bare-metal KVM/Firecracker/XFS stratum (separate environment from EnOSlib VMs).

```bash
export STRATUM_HOST_CLASS=bare_metal
PYTHONPATH=. python3 benchmark/scripts/build_opensandbox_fast_template.py \
  --env-file benchmark/configs/runtime.env \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
# Save OPENSANDBOX_FAST_TEMPLATE_ID into runtime.env
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_fast --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_fast --mode idle \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

**Stop if:** template mismatch, or `physically_reclaimed is None` (expected BLOCKED until Natalia’s host Firecracker reclaim probe lands — do not weaken acceptance).

### 4) Substrate explicit suspend/resume (mechanism experiment only)

Separate from native-idle. Do not interleave with idle integral collection.

```bash
PYTHONPATH=. python3 benchmark/run.py --platform substrate --mode explicit_suspend_resume \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
# Optional actor probe (diagnostic only): SUBSTRATE_ACTOR_CGROUP_PROBE=1
```

### 5) Final eight-cell VM + two-cell bare-metal validation on frozen SHA

```bash
# VM stratum (8 cells)
STRATUM_HOST_CLASS=vm \
PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
MODES="reference idle" PHASE=validation REPEATS=1 STOP_ON_FAIL=1 \
PRESERVE_DIR=... GIT_SHA=$(git rev-parse HEAD) \
  ./benchmark/scripts/run_controlled_matrix.sh validation

# Bare-metal stratum (2 cells) on Fast environment
STRATUM_HOST_CLASS=bare_metal \
PLATFORMS="opensandbox_fast" MODES="reference idle" \
PRESERVE_DIR=... GIT_SHA=$(git rev-parse HEAD) \
  ./benchmark/scripts/run_controlled_matrix.sh validation

# Build aggregate gate from both stratum docs (same git_sha/image/config/trace/idle)
PYTHONPATH=. python3 - <<'PY'
# load vm_stratum_gate.json + bare_metal_stratum_gate.json; write aggregate_campaign_gate.json
from pathlib import Path
import json
from benchmark.validation.gate import build_aggregate_campaign_gate_document
vm = json.loads(Path("VM_GATE").read_text())
bm = json.loads(Path("BM_GATE").read_text())
agg = build_aggregate_campaign_gate_document(
  vm_gate=vm, bare_metal_gate=bm,
  git_sha=vm["git_sha"], image=vm["image"],
  config_digest=vm["config_sha256"],
  trace_sha256=vm["trace_sha256"], idle_duration_s=vm["idle_duration_s"],
)
Path("aggregate_campaign_gate.json").write_text(json.dumps(agg, indent=2)+"\n")
print(agg["gate_pass"], agg.get("reasons"))
PY
```

### 6) Repeated experiments

Only after aggregate `gate_pass=true`:

```bash
# Still require explicit authorization before enabling:
# APPROVE_REPEATS=1 VALIDATION_GATE_REPORT=.../aggregate_campaign_gate.json \
#   ./benchmark/scripts/run_controlled_matrix.sh pilot 5
```

## Reservation / deploy notes (when authorized)

- EnOSlib paradoxe VMs for VM stratum; confirm CP→worker IdentitiesOnly SSH and `ssh -n` stdin fix.
- Substrate: checkout pin `90c70ed…`, set `SUBSTRATE_EXPECTED_COMMIT`, save `.state/substrate-commit.txt`.
- Preserve every cell to NFS before releasing OAR; failed preserve → exit 13, no gate authorization.
- Opt-in `SUBSTRATE_ACTOR_CGROUP_PROBE=1` only for diagnostic arms — never as a substitute for worker-pod campaign metrics.

## Stop conditions (any phase)

- Dirty tree under a claimed clean `GIT_SHA`
- Preserve failure or missing primary artifacts
- FAIL / BLOCKED cell under STOP_ON_FAIL=1
- Transport reconnect during OpenSandbox idle
- Mixing VM and bare-metal results into one homogeneous table
