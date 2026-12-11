# Scenario A adapter integration guide (for Natalia)

**Audience:** Agent Sandbox + OpenSandbox Batch/Fast owners.  
**Branch tip at writing:** see `git rev-parse HEAD` on `feat/scenario-a-ghcr-campaign-2026-12-10`.  
**Do not** weaken acceptance or enable `APPROVE_REPEATS=1` until the ten-cell
`full_campaign_gate` passes.

## Already done (Bingrui)

| Cell | Status |
| --- | --- |
| native_pod × reference/idle | Live **PASS** (OAR 4381822) |
| substrate × reference/idle | Live **PASS** (same campaign) |
| Frozen config / image / trace | Unchanged |

Preserve: `artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_20261211T131105Z/`

## Common adapter interface

Implement `benchmark.adapters.base.PlatformAdapter`:

| Method | Role |
| --- | --- |
| `acquire(config)` | Create sandbox; return `LogicalHandle` with meta |
| `execute_range(handle, start, end)` | Submit inclusive replay range |
| `status(handle, job)` | Terminal status **must** include `exit_code` + `completed_step` for GHCR |
| `health(handle)` | `/health`-equivalent; transport failures tagged |
| `read_workspace(handle)` | Files under `/testbed` for django-11099 checks |
| `release` / `release_with_reclaim` | Logical delete + physical reclaim probe |

Optional but used by Scenario A driver:

- `pause_transport` / `ensure_transport` (native idle)
- `verify_trace_sha256(handle, expected)`
- `observe_lifecycle` / `sample_resources`
- `read_workspace_detailed` / `run_in_sandbox_django_validator`

Register in `benchmark/run.py` `KNOWN_PLATFORMS` (OpenSandbox names are still in
`FUTURE_PLATFORMS` and refused until registered).

## Pinned workload (must match)

From `benchmark/configs/scenario_a_ghcr_status_api.yaml` (**do not edit** for campaign):

- Image: `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…`
- Trace SHA-256: `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`
- Command: `["python3", "/status_api_shim.py", "/trace.json"]`
- Provenance label: `ghcr_public_rebuilt_status_api_v1`
- Idle gap: 243 s (native idle only)
- Resources: cpu `2`, memory `4Gi`

## Acceptance criteria (must not weaken)

Event evidence via `benchmark.validation.acceptance.evaluate_run_dir`:

- Ordering: acquire → replay → terminal → verify per cycle; idle only between cycles
- Reference: 4 verifies; Idle: ≥7 verifies; 3 idle windows ≈243 s
- Usable resource samples + idle raw samples / coverage / integrals
- Trace verify when `REQUIRE_TRACE=1`
- Cleanup: distinguish logical delete vs physical reclaim (Pod/actor Gone ≠ SSH failure)

Matrix:

```bash
export PRESERVE_DIR=... GIT_SHA=$(git rev-parse HEAD)
export PLATFORMS="agent_sandbox"   # or opensandbox_* once registered
export MODES="reference idle"
export STOP_ON_FAIL=1 REQUIRE_TRACE=1 REQUIRE_PRESERVE=1
export CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
./benchmark/scripts/run_controlled_matrix.sh validation
```

## Metrics / labeling

| Metric | Notes |
| --- | --- |
| Resource integrals | Document **accounting boundary** (AS: sandbox pod cgroup; Substrate: worker pod — not actor-isolated) |
| `post_idle_*` | Not “resume latency” unless a real suspend→resume was observed |
| Explicit suspend/resume | Substrate-only mechanism mode; separate artifacts |

## Agent Sandbox (current)

- Adapter: `benchmark/adapters/agent_sandbox.py` (namespace `benchmark` in YAML)
- Offline: reclaim / GHCR launch tests present
- **Live:** not yet run — coordinate cluster/`benchmark` ns, same image tip
- Reclaim: Pod NotFound then cgroup probe; do not set `physically_reclaimed=True` on transport errors

## OpenSandbox Batch / Fast

- No Scenario A adapters yet (`FUTURE_PLATFORMS`)
- Fast needs bare-metal KVM/Firecracker/XFS stratum — **do not pool** with EnOSlib VM three-platform PASS as one matched five-arch dataset without disclosing strata
- Deliver adapter + offline tests + 1×ref/1×idle before claiming `full_campaign_gate`

## Coordination checklist

- [ ] Agree `GIT_SHA` / image digest before AS live cells
- [ ] AS reference then idle with NFS `PRESERVE_DIR`
- [ ] Share acceptance JSON + gate fragment
- [ ] Decide OpenSandbox in-scope for first full gate vs later stratum
- [ ] Never set `APPROVE_REPEATS=1` early

## Offline check

```bash
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -q
```
