# OpenSandbox measurement coordination (Natalia) — 2026-12-14

Integrate on branch `feat/scenario-a-five-platform-integration-2026-12-14`.
Do **not** duplicate work if Natalia already owns these fixes on
`feat/scenario-a-opensandbox-2026-12-13`; instead align on the interfaces below.

## A. Passive idle must not reconnect the SDK transport

**Issue:** `pause_transport()` closed the sandbox handle, but
`sample_resources()` / `observe_lifecycle()` called `_current_sandbox()` and
reconnected (with health polling), which can wake the sandbox or perturb native
idle.

**Integration fix landed in this branch** (`OpenSandboxAdapterBase`):

- `_transport_paused` flag set by `pause_transport()`
- `_current_sandbox()` refuses reconnect while paused
- Base `observe_lifecycle()` while paused returns **unknown**
  (`exists=None`, `unavailable_reason=sdk_transport_paused_lifecycle_unknown`)
- Batch overrides with **passive Kubernetes BatchSandbox CR + Pod** observation
  (no SDK reconnect); missing kubectl/API evidence stays `exists=None`
- `sample_resources()` returns unavailable / pod-cgroup while paused
- `ensure_transport()` clears the flag before reconnect + `/health`

**Regression:** pause + K8s lifecycle tests in
`benchmark/tests/test_opensandbox_batch.py`.

## B. Resource accounting — guest estimate vs host cgroup

| Backend | Preferred boundary | Secondary |
| --- | --- | --- |
| Batch | host pod-cgroup via SSH (`opensandbox_batch_pod_cgroup_v2_ssh`) | SDK guest `%` integral, labeled `cpu_usage_seconds_estimate=True` |
| Fast | **host Firecracker CPU/memory observation (pending Natalia)** | SDK guest metrics (labeled estimate) |

Batch `sample_resources()` prefers pod-cgroup and stays passive while paused.
Guest fallbacks must keep `accounting_boundary=opensandbox_sdk_guest_metrics` and
must not be pooled with Native Pod / Substrate host cgroup integrals.

## C. Fast idle acceptance completeness (critical)

**Implementing reclaim alone will not satisfy idle acceptance.** Fast native-idle
requires all of:

1. **Passive lifecycle observation** during transport-paused idle (CR / node /
   Firecracker identity continuity) — **no SDK reconnect**.
2. **Host-side Firecracker CPU/memory sampling** for idle integrals (not SDK
   guest percentage estimates).
3. **Physical reclaim** after CR Gone: host process/cgroup absence proof.

Until (1)–(3) are complete, Fast reference/idle cells remain non-authorizing
for the bare-metal stratum / aggregate gate. Do not weaken acceptance.

### Required interfaces (stubs / hooks on this branch)

1. `_capture_fast_host_reclaim_identities(handle)` — before destroy; capture
   `cr_uid`, `node_name`, and any controller-exposed pid/cgroup/vm fields.
2. `_probe_fast_host_physical_reclaim(handle, identities)` — after CR Gone;
   return `physically_reclaimed` True/False/None with explicit reasons.
3. **Still needed from Natalia:**
   - `observe_lifecycle` passive Fast path (K8s CR + host VM/process evidence)
   - `sample_resources` host Firecracker/cgroup counters while transport paused
   - Wire (2) to real host SSH/process/cgroup absence checks

## D. VM-stratum placement (post Dec 14 eight-cell)

Dec 14 Batch idle/ref ran on control-plane `virtual-158-28-1` (Burstable)
while NP/Sub/AS ran on worker `virtual-158-28-2`. Cause: default BatchSandbox
template `tolerations: [{operator: Exists}]`. Shared tip **`d0a8072`** (from `6bfa2f6`) overlays a
worker-pinned template (`placement_preflight --apply-batch-template
--probe-auth`) and sets Batch `resource_requests` = limits. Prefer landing Fast
on top of this tip without changing the workload contract. Freeze note:
`live_deploy_20261214T154720Z/NATALIA_SHARED_BENCHMARK_FREEZE.md`.

## Integration tests to keep green

- Batch pause/reconnect refusal
- Batch passive K8s lifecycle (Running / NotFound / kubectl unavailable → unknown)
- Batch pod-cgroup preference while paused
- Fast reclaim returns `physically_reclaimed is None` with explicit reason until host probe lands
- Acceptance still BLOCKED when physical reclaim is `None`
- runtime.env rejects `GIT_SHA` / `APPROVE_REPEATS`; empty OS credentials fail closed
- placement helpers + offline placement_preflight fixtures
