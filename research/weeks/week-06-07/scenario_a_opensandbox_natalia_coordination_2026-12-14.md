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
- `observe_lifecycle()` / `sample_resources()` return passive/unavailable payloads
- `ensure_transport()` clears the flag before reconnect + `/health`

**Regression:** `test_pause_transport_blocks_sdk_reconnect_during_idle` in
`benchmark/tests/test_opensandbox_batch.py`.

## B. Resource accounting — guest estimate vs host cgroup

| Backend | Preferred boundary | Secondary |
| --- | --- | --- |
| Batch | host pod-cgroup via SSH (`opensandbox_batch_pod_cgroup_v2_ssh`) | SDK guest `%` integral, labeled `cpu_usage_seconds_estimate=True` |
| Fast | host Firecracker process/cgroup observation (pending) | SDK guest metrics (labeled estimate) |

Batch `sample_resources()` now prefers pod-cgroup and stays passive while paused.
Guest fallbacks must keep `accounting_boundary=opensandbox_sdk_guest_metrics` and
must not be pooled with Native Pod / Substrate host cgroup integrals.

## C. Fast physical reclaim (acceptance stays BLOCKED)

CR NotFound alone is **insufficient**. Acceptance requires
`physically_reclaimed=True` with host evidence.

**Required interface** (stubbed in `OpenSandboxFastAdapter`):

1. `_capture_fast_host_reclaim_identities(handle)` — before destroy; capture
   `cr_uid`, `node_name`, and any controller-exposed pid/cgroup/vm fields.
2. `_probe_fast_host_physical_reclaim(handle, identities)` — after CR Gone;
   return:
   - `physically_reclaimed=True` only if Firecracker guest process **and**
     relevant cgroup are absent;
   - `False` if still present;
   - `None` + `unavailable_reason` on SSH/permission/path failure.

Until (2) is implemented, Fast idle/reference reclaim remains BLOCKED. Do not
weaken acceptance criteria.

## Integration tests to keep green

- Batch pause/reconnect refusal
- Batch pod-cgroup preference while paused
- Fast reclaim returns `physically_reclaimed is None` with explicit reason
- Acceptance still BLOCKED when physical reclaim is `None`
