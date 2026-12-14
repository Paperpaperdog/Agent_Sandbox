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
| Fast | **host Firecracker CPU/memory (`opensandbox_fast_firecracker_cgroup_v2_ssh` or `opensandbox_fast_firecracker_proc_ssh`, landed in `fd001a9`)** | SDK guest metrics (labeled estimate, non-idle fallback only) |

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

### Implemented Fast host interfaces (`fd001a9`, 20/20 offline tests OK + live bare-metal PASS)

1. `_capture_fast_host_reclaim_identities(handle)` — parses `metadata.annotations["sandbox.fast.io/assignment"]` JSON (`nodeName`, `fastletName`, `runtimeInstanceID`) + `status.placement`, resolves node IP, and discovers the Firecracker VMM process (`--id <cr_uid[:32]>`, PID, `starttime`, cgroup path, `dedicated_cgroup`, and jail dir) via SSH before destroy.
2. `observe_lifecycle(handle)` — passive K8s `sandboxes.sandbox.fast.io` CR + host Firecracker presence check (`source=kubernetes_fast_sandbox_cr_and_host`); never reconnects SDK while paused.
3. `sample_resources(handle)` — prefers dedicated per-VM cgroup v2 or per-Firecracker `/proc/<pid>/stat` + `VmRSS`/`Pss` over SSH (`cpu_usage_seconds_estimate=False`); refuses SDK reconnect while paused.
4. `_probe_fast_host_physical_reclaim(handle, identities)` — after CR Gone, verifies host Firecracker process (and dedicated cgroup if present) absence over SSH; returns `None` (acceptance `BLOCKED`) if host identity was not observed before delete or SSH fails, `False` (`FAIL`) if still present, and `True` (`PASS`) only on confirmed absence.

### Bare-metal OCI portability note (`nc_missing`)

Live Fast template build on `6103c724…` failed unconditionally in `opensandbox/fsb-sandboxtemplate-builder:release-1.2.0` with `SANDBOX_STARTUP_FAILED nc_missing`. Live bare-metal validation (OAR `4386202`) passed **2/2 PASS** using the minimal `+netcat-openbsd` derivative `12fbe34d…` ([`Dockerfile.status-api-fast-nc`](../../../benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc)) while leaving `scenario_a_ghcr_status_api.yaml` unchanged. See [`scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](scenario_a_fast_baremetal_validation_analysis_2026-12-14.md) for cross-stratum digest coordination before the aggregate gate.

## D. VM-stratum placement (post Dec 14 eight-cell)

Dec 14 Batch idle/ref ran on control-plane `virtual-158-28-1` (Burstable)
while NP/Sub/AS ran on worker `virtual-158-28-2`. Cause: default BatchSandbox
template `tolerations: [{operator: Exists}]`. Worker pin + Batch template overlay remain required for VM stratum. The **frozen unified** image for aggregate is `12fbe34d…` (+netcat; `FROM 6103c724…`) via
`benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` (config SHA
`9d490e45…`; Fast `use_server_proxy: true` for port-forward; shared Git SHA
`55a10e0cddec365694a1b29a03ebe07370225184`, CPython `3.14.11`, `opensandbox==1.3.0`). Historical
`6103c724…` config preserved. Clean-SHA bare-metal Fast 2-cell re-validation is now **COMPLETE (`2/2 PASS`)** on OAR `4386453` (`paradoxe-41`, preserved at `preserve_fast_bm_frozen_20261214T180803Z/`, `bare_metal_stratum_gate.json` `gate_pass: true`); aggregate gate now awaits only the unbroken 8-cell VM stratum gate on `55a10e0`.
Freeze note: `live_deploy_20261214T154720Z/NATALIA_SHARED_BENCHMARK_FREEZE.md`.

## Integration tests to keep green

- Batch pause/reconnect refusal
- Batch passive K8s lifecycle (Running / NotFound / kubectl unavailable → unknown)
- Batch pod-cgroup preference while paused
- Fast reclaim returns `physically_reclaimed is None` when host identity was not observed pre-delete or SSH fails; `True` only on confirmed host process/cgroup absence
- Fast passive lifecycle and host CPU/memory sampling make zero SDK reconnects while paused
- Acceptance still BLOCKED when physical reclaim is `None`
- runtime.env rejects `GIT_SHA` / `APPROVE_REPEATS`; empty OS credentials fail closed
- placement helpers + offline placement_preflight fixtures
