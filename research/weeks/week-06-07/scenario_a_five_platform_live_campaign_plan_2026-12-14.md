# Scenario A — Final unbroken eight-cell VM validation (prep)

**Branch tip (proposed shared SHA):** `d0a80727b2b386a50c427a5b75a6a69b4cf92ba4`  
(hardening at `6bfa2f6`; prep tooling fast-forward)  
**Natalia freeze:** [`NATALIA_SHARED_BENCHMARK_FREEZE.md`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T154720Z/NATALIA_SHARED_BENCHMARK_FREEZE.md)

**Do not create a new OAR reservation without explicit authorization.**  
**Do not launch live experiments until authorized.**  
**Keep `APPROVE_REPEATS` disabled.**  
**Do not modify the frozen workload contract** (image / trace / 15 steps / 243 s idle).  
**Do not retroactively mark** the failed `…T150902Z` `vm_stratum_gate` as PASS.  
Preserve historical **`PASS_WITH_BATCH_RETRY`** evidence.

Frozen contract: GHCR `6103c724…`, trace `67e2693…`, 15 steps / 4 cycles, idle
243 s. Substrate pin `90c70ed99d806e449f2061c81c67e1be0adc6e67`. Config SHA
`ed498424…`.

## Historical (preserve)

| Campaign | Result |
| --- | --- |
| Dec 11 / 13 NP+Substrate | PASS |
| Dec 14 AS+Batch (after capacity relief) | PASS |
| Dec 14 eight-cell tip `ea1e753` | **`PASS_WITH_BATCH_RETRY`** (8/8 across two stamps; original `vm_stratum_gate` false) |

## Coordination with Natalia (before live)

1. Confirm shared campaign SHA **`d0a8072`** (or a fast-forward that does not
   change the workload contract) so Fast integration can merge afterward
   without forcing a second VM eight-cell.
2. Keep Fast host probes on the bare-metal stratum only.
3. Ack placement disclosure: Dec 14 Batch on CP vs worker for NP/Sub/AS.

## Preflight checklist (authorized reservation only — do not run yet)

Export once (clean tree; `GIT_SHA` must equal `git rev-parse HEAD`):

```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
export GIT_SHA=$(git rev-parse HEAD)   # expect d0a8072… or agreed tip
export STRATUM_HOST_CLASS=vm
export PRESERVE_DIR=/path/to/nfs/preserve_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE=benchmark/configs/runtime.env
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
# export SCENARIO_A_WORKLOAD_NODE=<Ready worker>   # optional explicit pin
```

### 1) Worker Ready and schedulable

```bash
kubectl get nodes -o wide
PYTHONPATH=. python3 benchmark/scripts/cluster_capacity_preflight.py --kubectl \
  --required-memory 4Gi --margin-memory 512Mi
```

Placement preflight must report `worker_schedulable.ok=true` (Ready, not
cordoned, not control-plane).

### 2) Credentials + Batch template overlay rollout + OpenSandbox auth

```bash
PYTHONPATH=. python3 benchmark/scripts/placement_preflight.py --kubectl \
  --platforms "native_pod substrate agent_sandbox opensandbox_batch" \
  --apply-batch-template \
  --probe-auth
```

Require JSON: `ok=true`, `batch_template.applied=true`,
`batch_template.verification.ok=true` (ConfigMap pin, no `Exists` toleration,
server mount + ready replicas), `opensandbox_auth.ok=true` (GET `/v1/sandboxes`
with `OPEN-SANDBOX-API-KEY`; key never printed).

Also confirm OS capacity relief still applied:

```bash
kubectl -n opensandbox-system get deploy opensandbox-ingress-gateway opensandbox-server \
  -o custom-columns=NAME:.metadata.name,REPLICAS:.spec.replicas,REQ:.spec.template.spec.containers[0].resources.requests
```

### 3) Live smoke — inspect placement, requests/limits, QoS (all containers)

After short create/smoke per platform (authorized only), inspect the workload
pod (include OpenSandbox execd **init** / injected containers):

```bash
# Example after a smoke pod exists:
PYTHONPATH=. python3 benchmark/scripts/workload_smoke_inspect.py --kubectl \
  --namespace <ns> --pod <name> \
  --expected-node "$SCENARIO_A_WORKLOAD_NODE" \
  --platform <native_pod|agent_sandbox|opensandbox_batch|substrate>
```

Pass criteria per smoke pod:

- `node_name` == intended worker (`placement_ok`)
- `qos` == `Guaranteed` (or document why an injected container forces otherwise
  before matrix)
- Per-container `requests`/`limits` recorded for **init + app** containers
- `has_exists_toleration` == false for Batch

Substrate: confirm `assigned_node` == intended worker after actor resume.
Pre-pull frozen image on the worker; AS CRDs Ready; Substrate pin
`SUBSTRATE_EXPECTED_COMMIT=90c70ed…`.

### 4) OpenSandbox authentication before matrix

Already covered by `--probe-auth` above. Do **not** start the matrix if auth
probe fails or `OPEN_SANDBOX_API_KEY` / `DOMAIN` are empty. Matrix also
fail-closes on empty credentials at startup.

## Single unbroken eight-cell (authorization required)

```bash
STRATUM_HOST_CLASS=vm \
PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch" \
MODES="reference idle" \
STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1 \
APPROVE_REPEATS=0 \
GIT_SHA=$(git rev-parse HEAD) \
SCENARIO_A_WORKLOAD_NODE="$SCENARIO_A_WORKLOAD_NODE" \
PRESERVE_DIR="$PRESERVE_DIR" \
ENV_FILE=benchmark/configs/runtime.env \
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml \
OUT_ROOT=results/scenario_a_vm_eight_cell_$(date -u +%Y%m%dT%H%M%SZ) \
  ./benchmark/scripts/run_controlled_matrix.sh validation
```

Expect: eight PASS cells, `vm_stratum_gate.json` with `gate_pass: true`, durable
preserve, every cell `expected_node` == observed worker.

## Stop conditions

- Natalia shared-SHA not confirmed / dirty tree / tip ≠ agreed SHA
- Worker not Ready/schedulable; Batch overlay verification fail; auth probe fail
- Smoke shows CP placement, Exists toleration, or unexpected Burstable QoS
- Preserve failure; FAIL/BLOCKED under `STOP_ON_FAIL=1`
- Enabling `APPROVE_REPEATS` without aggregate PASS + authorization

## Later (not this prep)

- Bare-metal OpenSandbox Fast (Natalia host FC probes)
- Substrate explicit suspend/resume (mechanism only)
- Aggregate gate → repeats only after VM + bare-metal stratum PASS
