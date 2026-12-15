# Formal VM experimental campaign — 40-session protocol

**Status:** Infrastructure reservation submitted; **formal matrix not launched**.  
**`APPROVE_REPEATS=0`** until explicit human authorization after prep completes.

| Role | SHA |
| --- | --- |
| Authorization tools | `e22140beaa987659357d366cf52e1dd51df4adfe` |
| Execution source | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| OAR (prep) | `4386977` (`rennes-paradoxe-bjin-00`, walltime **12:00:00**) |
| Scheduled start (queue) | **2026-12-16 09:02:01** (local) — FIFO; paradoxe busy until then |

## Scope

| Dimension | Value |
| --- | --- |
| Platforms | `native_pod`, `substrate`, `agent_sandbox`, `opensandbox_batch` |
| Modes | `reference`, `idle` |
| Repetitions | **5** successful formal sessions per cell |
| Sessions | **4 × 2 × 5 = 40** |
| Stratum | VM only (`STRATUM_HOST_CLASS=vm`) |
| Exclusions | OpenSandbox Fast; smoke/validation cells; failed attempts |

Do **not** count smoke tests, validation eight-cell history, or failed attempts as
successful formal repetitions.

### Scheduled attempts vs successful repetitions

| Term | Meaning |
| --- | --- |
| Scheduled attempt | One matrix slot `(platform, mode, s)` for `s` in `1..5` (40 slots) |
| Successful repetition | Only a cell with acceptance **PASS** (and preserve OK) |
| Failed attempt | Any non-PASS cell; archived under its run dir / `failed_attempts/`; **kept** |

`REPEATS=5` schedules five attempts per cell. Failures use distinct
`__attemptN` directories via `allocate_dir` and are **never silently replaced**.
A `(platform, mode)` is complete only when **five PASS** cells exist; do not
treat five scheduled attempts as five successes if some failed.

## Frozen contract (unchanged)

| Field | Value |
| --- | --- |
| Config | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| Config SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Image | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d…` |
| Trace | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Idle | 243 s × 3 gaps (idle mode) |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` (Batch) |
| Python | CPython **3.14.11** + exact 18-pin `benchmark/requirements.txt` |

## Cache policy (before formal measurements)

1. **Pre-pull** workload image on CP and worker (`ctr -n k8s.io images pull`) during
   prep; confirm digest `12fbe34d…` present on both nodes.
2. **Warm path before formal matrix (not counted):** one discarded reference smoke
   per platform is allowed **only** if documented as `WARMUP_DISCARD` and **not**
   written into the formal `OUT_ROOT`. Prefer relying on prep smokes already done.
3. **During formal matrix:** do **not** flush containerd/image caches between
   sessions; do **not** reboot nodes; do **not** recreate WorkerPool / Batch
   templates mid-matrix.
4. **OpenSandbox Batch:** keep `opensandbox-server` port-forward alive; do not
   reinstall charts mid-matrix.
5. **Substrate:** keep WorkerPool / registry warm; do not re-run `deploy-all`
   mid-matrix.
6. If a cell fails and is retried, the failed attempt is archived under
   `failed_attempts/` and **excluded** from the five successful reps.

## Execution order

Matrix runner default is platform-major × mode (`reference` then `idle`) with
`REPEATS=5` as the outer session index:

```text
for s in 1..5:
  for platform in native_pod substrate agent_sandbox opensandbox_batch:
    for mode in reference idle:
      run cell  →  ${platform}_${mode}_s${s}
```

Rationale: interleave platforms within each repeat round so temporal drift
affects all platforms similarly; keep mode pairing (ref/idle) adjacent per
platform for paired analysis.

`STOP_ON_FAIL=0` for formal pilot (continue after failure; archive failure;
do not increment successful-rep counter for that cell until PASS).

## Node placement

| Requirement | Policy |
| --- | --- |
| Workload node | Single Ready non-control-plane worker (`SCENARIO_A_WORKLOAD_NODE`) |
| Batch template | `placement_preflight.py --apply-batch-template` (worker pin, no `Exists`) |
| QoS | NP/AS Guaranteed 2/4Gi; Batch main Guaranteed requests=limits; document init Burstable |
| Fail closed | Any cell landing off the pinned worker is FAIL / not counted |

## Resource accounting boundaries (do not pool)

| Platform | Boundary |
| --- | --- |
| Native Pod / Agent Sandbox | pod cgroup `cgroup_v2_ssh` |
| Substrate | worker-pod cgroup `worker_pod_cgroup_v2_ssh` |
| OpenSandbox Batch | Batch pod cgroup `opensandbox_batch_pod_cgroup_v2_ssh` |

Report integrals separately; do not rank platforms from pooled idle GiB·s.

## Failure handling

1. Preserve primary failure artifacts even if cleanup fails.
2. Failed cell → keep distinct attempt dir; copy to `$PRESERVE/failed_attempts/<stamp>/`.
3. Successful PASS with reclaim → counts toward the five **successful** reps.
4. **Abort formal execution immediately** on preserve failure (rc 13), reclaim
   failure, or other infrastructure/measurement failures — even when
   `STOP_ON_FAIL=0` allows ordinary workload FAIL cells to be recorded and
   continued. Use `run_controlled_matrix_formal_vm.sh` for this policy.
5. If fewer than five PASS remain feasible given walltime, **stop** and report
   incomplete campaign rather than diluting success criteria.
6. Never set `APPROVE_REPEATS` from `runtime.env`.

## Statistical analysis plan (pre-registered)

For each `(platform, mode)` with five successful sessions:

| Metric family | Primary summaries |
| --- | --- |
| Acquire / first-exec / cleanup latency | median, mean, min, max, sample SD (n=5) |
| Idle (idle mode only) | per-window and total idle CPU-seconds & memory GiB·s; coverage |
| Post-idle verification latency | median + SD |
| Correctness | all five must PASS acceptance (binary gate) |

Comparisons across platforms use **paired** repeat index `s` where possible.
Do not mix validation-only or smoke timings into formal n=5 sets.
Do not pool VM integrals with bare-metal Fast.

## Estimated duration (from prior unbroken 8-cell `20261214T215125Z`)

| Item | Estimate |
| --- | --- |
| Prior 8-cell wall clock | **52.8 min** |
| Linear 40-session scale (×5) | **~4.4 h** |
| +20% contingency | **~5.3 h** |
| Prep (deploy + platforms + smoke) | **~3–4 h** (separate) |
| Prep OAR walltime | **12 h** (job `4386977`) |

Formal matrix should not start unless **≥6.5 h** walltime remain after prep.

## Exact command (after prep PASS + human `APPROVE_REPEATS` authorization)

```bash
# Frontend pins (rsync sources):
#   tools: /home/bjin/tools-e22140b @ e22140b…
#   exec:  /home/bjin/exec-vm-44228aa @ 44228aa…
AGG=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
VM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
BM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json

# On CP (after prep rsync):
export KUBECONFIG=/etc/kubernetes/admin.conf
export STRATUM_HOST_CLASS=vm
export SCENARIO_A_WORKLOAD_NODE=<Ready worker hostname>
export EXECUTION_REPO=/root/Agent_Sandbox          # rsynced execution tip
export PYTHONPATH=/root/Agent_Sandbox_tools         # rsynced tools tip e22140b
export PATH=/root/.venv-py314/bin:$PATH
export CONFIG=/root/Agent_Sandbox/benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml
export VALIDATION_GATE_REPORT=/root/Agent_Sandbox_tools/$AGG
export ORIGINAL_VM_GATE=/root/Agent_Sandbox_tools/$VM_GATE
export ORIGINAL_BM_GATE=/root/Agent_Sandbox_tools/$BM_GATE
export PLATFORMS="native_pod substrate agent_sandbox opensandbox_batch"
export MODES="reference idle"
export STOP_ON_FAIL=0
export PRESERVE_DIR=/home/bjin/preserve/scenario_a_formal_vm_40_$(date -u +%Y%m%dT%H%M%SZ)
export ENV_FILE=/root/Agent_Sandbox/benchmark/configs/runtime.env
export OUT_ROOT=/root/results/scenario_a_formal_vm_40_$(date -u +%Y%m%dT%H%M%SZ)
# ONLY after explicit authorization:
# export APPROVE_REPEATS=1

# Formal wrapper (evidence): stops on preserve/reclaim/infra; records ordinary FAIL.
bash /root/run_controlled_matrix_formal_vm.sh pilot 5
```

## Durable preservation

- Frontend: `/home/bjin/preserve/scenario_a_formal_vm_prep_<stamp>/` (prep)
- Formal: NFS/home preserve dir **required** (`REQUIRE_PRESERVE=1`)
- Original gates remain immutable; hashes re-checked at authorization time
