# Formal repeat experimental protocol (Scenario A)

**Status:** Launch-path authorization tools are readiness-gated by the offline
audit. **`APPROVE_REPEATS` remains `0` until a separate human authorization.**
Do not create OAR reservations or launch live cells from this document alone.

## Distinguished revisions

| Role | Full SHA |
| --- | --- |
| Experimentally validated **VM** execution source | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Experimentally validated **Fast** execution source | `55a10e0cddec365694a1b29a03ebe07370225184` |
| Aggregate / equivalence **verification-tool** revision | `af9fdf01db0c09be870463b1cef497df88e5e98d` (see gate) |

Workload adapters/config at the execution checkout must match the stratum tip.
Authorization tools (matrix script + `benchmark.validation.*`) may come from a
newer tools tree via `PYTHONPATH` / script path. **Never** set `GIT_SHA` to the
verification-tool revision to bypass the stratum pin.

## Frozen contract (unchanged)

| Field | Value |
| --- | --- |
| Config | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d…` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Idle | `243` s |
| Python | CPython **3.14.11** + exact `benchmark/requirements.txt` (`opensandbox==1.3.0`) |

## Artifact paths

```text
AGG=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
VM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
BM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json
TOOLS=<clone containing authorization-tool commits / this branch tip>
```

Preserve both original gates byte-for-byte (`ORIGINAL_*` paths above).

## Host preparation

1. CPython `3.14.11` venv; `pip install -r benchmark/requirements.txt` (exact pins).
2. Detached execution checkout at the stratum tip:

   ```bash
   git fetch --all
   git worktree add --detach "$HOME/exec-vm-44228aa" 44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8
   git worktree add --detach "$HOME/exec-fast-55a10e0" 55a10e0cddec365694a1b29a03ebe07370225184
   ```

3. Tools tree = clone with the fixed `run_controlled_matrix.sh` / gate verifier.
4. Re-run offline audit (optional on the execution host):

   ```bash
   PYTHONPATH="$TOOLS" python3 "$TOOLS/benchmark/scripts/audit_repeat_authorization_offline.py"
   ```

## VM stratum repeats (after human `APPROVE_REPEATS` authorization)

```bash
TOOLS=/path/to/Agent_Sandbox   # authorization-tool revision
EXEC="$HOME/exec-vm-44228aa"   # HEAD must be 44228aa…

export KUBECONFIG=/etc/kubernetes/admin.conf
export STRATUM_HOST_CLASS=vm
export SCENARIO_A_WORKLOAD_NODE=<Ready non-control-plane worker>
export EXECUTION_REPO="$EXEC"
export PYTHONPATH="$TOOLS${PYTHONPATH:+:$PYTHONPATH}"
export CONFIG="$EXEC/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml"
export VALIDATION_GATE_REPORT="$TOOLS/$AGG"
export ORIGINAL_VM_GATE="$TOOLS/$VM_GATE"
export ORIGINAL_BM_GATE="$TOOLS/$BM_GATE"
export PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch"
export MODES="reference idle"
export PRESERVE_DIR=/path/to/nfs/preserve_vm_repeats_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE="$EXEC/benchmark/configs/runtime.env"   # local secrets only
# Do NOT export GIT_SHA when .git is present — HEAD is authoritative.
# APPROVE_REPEATS=1 only after explicit human authorization:
# export APPROVE_REPEATS=1

bash "$TOOLS/benchmark/scripts/run_controlled_matrix.sh" pilot 5
```

## Fast / bare-metal stratum repeats (after human authorization)

```bash
TOOLS=/path/to/Agent_Sandbox
EXEC="$HOME/exec-fast-55a10e0"   # HEAD must be 55a10e0…

export KUBECONFIG=/etc/kubernetes/admin.conf
export STRATUM_HOST_CLASS=bare_metal
export EXECUTION_REPO="$EXEC"
export PYTHONPATH="$TOOLS${PYTHONPATH:+:$PYTHONPATH}"
export CONFIG="$EXEC/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml"
export VALIDATION_GATE_REPORT="$TOOLS/$AGG"
export ORIGINAL_VM_GATE="$TOOLS/$VM_GATE"
export ORIGINAL_BM_GATE="$TOOLS/$BM_GATE"
export PLATFORMS="opensandbox_fast"
export MODES="reference idle"
export PRESERVE_DIR=/path/to/nfs/preserve_fast_repeats_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE="$EXEC/benchmark/configs/runtime.env"
# export APPROVE_REPEATS=1   # only after explicit human authorization

bash "$TOOLS/benchmark/scripts/run_controlled_matrix.sh" pilot 5
```

## Refuse conditions (fail closed)

- `APPROVE_REPEATS≠1`
- Missing / wrong `STRATUM_HOST_CLASS` or mixed platforms across strata
- Execution `HEAD` ≠ experimentally validated stratum SHA
- `GIT_SHA` override ≠ `HEAD` (spoof)
- Equivalence certificate fails Git re-verify or original gate SHA-256 mismatch
- Image / config / trace / idle mismatch
- Python ≠ `3.14.11` or requirements lock drift on the execution host

## What this protocol does not do

- Does not rewrite original stratum gates
- Does not re-run the ten validation cells
- Does not enable `APPROVE_REPEATS` by itself
- Does not create OAR reservations
