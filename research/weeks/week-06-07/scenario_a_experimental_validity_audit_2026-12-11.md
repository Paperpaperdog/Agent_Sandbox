# Scenario A experimental validity audit (11 December 2026)

**Basis:** driver/adapters at tip after four-cell PASS (`f5b5157` evidence;
implementation review includes subsequent runsc harden). Frozen campaign config
unchanged: `benchmark/configs/scenario_a_ghcr_status_api.yaml`.

## Confirmed strengths

| Check | Evidence |
| --- | --- |
| No workload interaction during native idle | `_idle` pauses transport; orchestration test asserts `status_polls_during_idle == 0` |
| No hidden pre-verify resume on native-idle | Comment + tests: no `resume_transport` before follow-up; Substrate uses `ensure_transport` only inside `_post_idle_followup` |
| Post-idle checkpoint before next replay | `_post_idle_followup` → `_verify_body(checkpoint_cycle)` then next cycle |
| Cumulative verifies | Idle expects ≥7 verifies (4 post-replay + 3 post-idle); acceptance enforces |
| Explicit suspend gated | `suspend_sandbox` only when `experiment_kind == explicit_suspend_resume` |
| Latency naming | `post_idle_checkpoint_verification_latency` definition = idle end → prior-checkpoint verify (**not** labeled resume) |
| Cleanup vs success | `workload_success` then cleanup; primary error preserved if cleanup fails |
| Four-cell results frozen | Do not mutate acceptance of `matrix_20261211T150845Z` |

## Measurement biases and limitations (confirmed)

### Accounting boundaries

| Platform | Resource sample source | Boundary |
| --- | --- | --- |
| Native Pod | Workload Pod cgroup v2 via SSH | Isolated workload pod |
| Substrate | **Worker** Pod cgroup v2 via SSH (`source=worker_pod_cgroup_v2_ssh`) | Shared worker; meta `resource_accounting_boundary=worker_pod_cgroup_not_isolated_actor` |

**Confirmed:** Substrate adapter does **not** currently expose an actor-isolated
cgroup path comparable to the Native Pod workload pod. Cross-platform CPU/memory
integrals are **not** apples-to-apples; compare only with this boundary disclosed,
or treat Substrate figures as upper-bound worker-level cost.

**Hypothesis:** Actor-level runsc/cgroup accounting may exist inside
`/var/lib/ate/actors/<uid>/` on the worker; not wired into `sample_resources`.
Diagnostic / future work — do not invent numbers.

### Logical vs physical reclaim

| Platform | Logical delete | Physical reclaim signal |
| --- | --- | --- |
| Native Pod | Pod delete | Tri-state cgroup probe; SSH failure ≠ success |
| Substrate | `kubectl-ate delete actor` | Actor Gone + actor dir / runsc-root absent; **worker pod may remain** |
| Agent Sandbox | Sandbox delete | Pod NotFound then cgroup probe; Pod Gone ≠ physical |

Do not equate worker-pod survival after Substrate actor delete with failed reclaim.

### Observation side effects (hypothesis, secondary)

Every 5 s during idle: `kubectl-ate get actor`, `kubectl-ate top worker`, SSH
cgroup read. No workload HTTP. Unlikely to explain lack of Substrate suspend
(auto-suspend unsupported); still a validity caveat if a future activity
detector appears. Diagnostic plan isolates “minimal observe” vs “current
instrumentation.”

### Missing samples / cgroup identity

Driver persists `raw_resource_samples` and `measurement_coverage`; integrals
segment on identity/reset/missing (no zero-fill). Acceptance requires usable
values and positive idle coverage. **Keep these criteria.**

## Issues that are not defects for native-idle science

- Substrate stayed RUNNING → expected under explicit-suspend product model.
- `full_campaign_gate=false` → expected until five platforms × two modes PASS.
- `post_idle_to_next_replay_completion` includes transport ensure + verify + next
  replay — composite UX latency, not mechanism resume time.

## Recommendations

1. Disclose Substrate worker-pod accounting in all comparative tables.
2. Never call post-idle latency “resume latency” unless a SUSPENDED→RUNNING
   transition was observed (or experiment_kind is explicit_suspend_resume).
3. Optional: add actor-level resource sampler behind an explicit
   `accounting_boundary` label once a stable path is proven.
4. Proceed with Agent Sandbox live cells under the same acceptance contract;
   do not weaken gates for OpenSandbox placeholders.
