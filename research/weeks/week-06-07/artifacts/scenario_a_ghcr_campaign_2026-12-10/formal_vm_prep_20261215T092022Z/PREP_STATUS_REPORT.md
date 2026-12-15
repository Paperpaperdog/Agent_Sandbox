# Formal VM prep status report — 2026-12-15

## Verdict

| Item | Status |
| --- | --- |
| Tools tip `e22140b` | **OK** — detached worktree `/home/bjin/tools-e22140b` |
| Execution worktree `44228aa` | **OK** — `/home/bjin/exec-vm-44228aa` (detached) |
| Original gate hashes | **OK** BM `d3e8b720…` / VM `d562b37d…` |
| Aggregate gate | **OK** SHA-256 `88b4a02c…` (equivalence-aware) |
| Frontend launch-path audit | **OK** `LAUNCH_PATH_READY_AUDIT_HOST_RUNTIME_NOT_READY` |
| OAR reservation | **`4386977`** submitted (12h) — **prep only** |
| OAR state | **Waiting** — scheduled start **2026-12-16 09:02:01** |
| EnOSlib deploy | **Blocked on OAR start** (PID waiting) |
| Platform install / smoke | **Pending** (orchestrator waiting) |
| Host Python 3.14.11 + lock | **Pending** (on CP after deploy) |
| Aggregate auth dry-run on CP | **Pending** (orchestrator after smoke) |
| Formal 40-session matrix | **Not launched** (`APPROVE_REPEATS=0`) |

**Prep orchestration hardened** (see `HARDEN_AUDIT_20261215.md`): clean full-git CP sync, Batch smoke fail-closed, preserve probe, ≥6.5 h walltime gate for `PREP_COMPLETE`, formal wrapper stop-on-infra. Orchestrator restarted; deploy + OAR untouched.

**Remaining blocker:** paradoxe capacity — job FIFO-scheduled for **2026-12-16 09:02:01**. Deploy + hardened orchestrator will continue when Running. No formal matrix until explicit `APPROVE_REPEATS` after `PREP_COMPLETE_AWAITING_APPROVE_REPEATS`.

## OAR

```text
Job:        4386977
Name:       rennes-paradoxe-bjin-00
Walltime:   12:00:00
Queue:      default
State:      Waiting
Scheduled:  2026-12-16 09:02:01
Resources:  paradoxe /nodes=1 + slash_22
Assigned:   (none until Running)
```

Remaining walltime once Running: **12:00:00** from start. Prep estimate ~3–4 h;
formal 40-session estimate ~5.3 h — **do not** start formal matrix unless ≥6.5 h remain after prep.

## Source binding

| Role | Path / SHA |
| --- | --- |
| Authorization tools | `/home/bjin/tools-e22140b` @ `e22140beaa987659357d366cf52e1dd51df4adfe` |
| Execution source | `/home/bjin/exec-vm-44228aa` @ `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Docs tip (not rsynced as tools) | `/home/bjin/Agent_Sandbox` @ `2f5c21e` (protocol/status only) |

## Gate hashes (re-verified 2026-12-15)

```text
d3e8b720f57c514a1e0179dfbee0136db866b2590b71f78f06dc6558335ab629  bare_metal_stratum_gate.json
d562b37dbcdc7403737e977e9a633b959fadf3c429b8a364eb75681b39663ca7  vm_stratum_gate.json
88b4a02c640dc6e6657363a814c27e8928a7a0d39832e7bbda1062acfab102e7  aggregate_campaign_gate.json
```

Original gates not rewritten. Aggregate gate remains equivalence-aware.

## Aggregate authorization dry-run (frontend mirror)

Artifact: `frontend_auth_audit_dryrun.txt`

| Check | Result |
| --- | --- |
| Verdict | `LAUNCH_PATH_READY_AUDIT_HOST_RUNTIME_NOT_READY` |
| `APPROVE_REPEATS=0` refuse | **true** |
| Git-SHA spoof refuse | **true** |
| VM matrix dry-run exit 0 | **true** (16× BLOCKED dry_run) |
| Fast matrix dry-run exit 0 | **true** (4× BLOCKED dry_run) |
| Frontend Python/lock | Expected mismatch (3.13.5 / incomplete lock) — **CP install required** |

CP host audit (CPython 3.14.11 + exact 18-pin lock + auth dry-runs) runs automatically after deploy via `orchestrate_formal_vm_prep.sh`.

## Infrastructure and smoke

| Step | Status |
| --- | --- |
| Four-platform deploy | Pending OAR Running |
| Cluster readiness / capacity | Pending |
| Worker placement / SSH / cgroup | Pending |
| Batch template overlay + auth + QoS | Pending |
| Image pre-pull + essential smokes | Pending |
| Durable preserve under `/home/bjin/preserve/…` | Dir created; probe after deploy |

## Proposed execution schedule and cache policy

See `FORMAL_VM_40_SESSION_PROTOCOL.md`:

- **Order:** for `s` in 1..5 × platforms `{native_pod, substrate, agent_sandbox, opensandbox_batch}` × modes `{reference, idle}` → 40 sessions
- **Cache:** pre-pull during prep; no flush/reboot/reinstall mid-matrix; failed attempts → `failed_attempts/` (not counted)
- **Placement:** single pinned Ready worker; Batch template apply; Guaranteed 2/4Gi (document Batch init Burstable)
- **Accounting:** per-platform cgroup integrals; no pooling across platforms or with Fast BM
- **Stats:** median/mean/min/max/SD (n=5) per `(platform, mode)`; paired by repeat index

## Exact command for the 40-session matrix

**Do not run until prep PASS + explicit human `APPROVE_REPEATS=1`.**

```bash
TOOLS=/home/bjin/tools-e22140b          # e22140b…
EXEC=/home/bjin/exec-vm-44228aa         # 44228aa… detached worktree
AGG=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json
VM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json
BM_GATE=research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json

# On CP (or with kubectl/SSH env equivalent):
export KUBECONFIG=/etc/kubernetes/admin.conf
export STRATUM_HOST_CLASS=vm
export SCENARIO_A_WORKLOAD_NODE=<Ready worker hostname>
export EXECUTION_REPO=/root/Agent_Sandbox          # rsynced execution tip
export PYTHONPATH=/root/Agent_Sandbox_tools         # rsynced tools tip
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

bash /root/Agent_Sandbox_tools/benchmark/scripts/run_controlled_matrix.sh pilot 5
```

## Estimated experiment duration

| Basis | Value |
| --- | --- |
| Prior 8-cell (`20261214T215125Z`) | 52.8 min |
| 40 sessions (×5) | ~4.4 h |
| +20% contingency | **~5.3 h** |
| Prep (deploy + platforms + smoke) | ~3–4 h (separate; this OAR) |

## Paths

| Item | Path |
| --- | --- |
| Evidence | `research/.../formal_vm_prep_20261215T092022Z/` |
| Preserve | `/home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/` |
| Protocol | `FORMAL_VM_40_SESSION_PROTOCOL.md` |
| Orchestrator | `orchestrate_formal_vm_prep.sh` (no formal matrix) |

## Approvals held

- No formal repeats launched
- `APPROVE_REPEATS` remains **0**
- Frozen runtime / original gates not rewritten
- Smoke / validation / failed attempts will not count as formal reps
