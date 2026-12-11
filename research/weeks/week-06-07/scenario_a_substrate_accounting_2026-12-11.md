# Substrate resource accounting boundary (11 December 2026)

## Confirmed finding

**Reliable campaign integrals continue to use the worker-pod cgroup** sampled via
node SSH (`source=worker_pod_cgroup_v2_ssh`,
`accounting_boundary=worker_pod_cgroup_not_isolated_actor`).

This measures the **entire worker pod**, which may host infrastructure for one
or more actors. It must **not** be presented as isolated actor / application
consumption, and it is **not** directly comparable to Native Pod workload-pod
cgroup samples.

## Upstream actor / sandbox accounting (documentation)

From ateworker-gvisor `stats.go` (Agent Substrate v1.0.1 lineage):

- Inside the worker’s **private cgroup namespace**, runsc places the sandbox
  (sentry + gofers) in a sandbox cgroup leaf.
- Per-container leaves under that sandbox are discovery markers and stay empty.
- The unit of measurement is the **SANDBOX**, including sentry overhead — not
  process-isolated application threads comparable to runc/Native Pod.
- Public API/path for keyed reads is worker-internal (`GetWorkloadStats`);
  host kubepods SSH cannot see that leaf.

OpenTelemetry / `ate.stats.*` / issue #550 describe template-aggregated
telemetry; our Grid'5000 pin does not yet expose a campaign-ready,
offline-tested path equivalent to Native Pod integrals.

## Adapter behavior (this branch)

`SubstrateAdapter.sample_resources`:

1. **Primary:** worker-pod cgroup via SSH (unchanged for Scenario A integrals).
2. **Secondary probe:** `kubectl exec` into the worker to locate a cgroup path
   containing the actor UID and read `cpu.stat` / `memory.current`. Result is
   stored under `actor_sandbox_cgroup` with
   `comparable_to_native_pod_workload_cgroup: false` when available.
3. Probe failure is recorded; it does **not** fail the sample or overwrite
   worker-pod counters.

## Recommendation

- Keep publishing worker-pod integrals with the boundary label.
- Treat sandbox-leaf numbers as optional mechanism evidence only.
- Do not mix NP workload-pod and Substrate worker-pod series in one unlabeled
  comparison table.
