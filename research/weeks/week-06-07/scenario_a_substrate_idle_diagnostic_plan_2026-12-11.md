# Substrate idle diagnostic plan (11 December 2026)

**Purpose:** Isolate native idle behavior without altering the frozen Scenario A
campaign config or invalidating the four-cell PASS set.

**Live execution:** **blocked** until an authorized Grid'5000 reservation exists.
Do **not** create/extend/cancel OAR jobs without operator authorization.
Offline artifacts + exact resume commands are prepared below.

## Scientific questions

1. With **no** Scenario A instrumentation, does an actor leave `RUNNING` for ≥243 s
   and for a longer window (e.g. 600 s)?
2. Does every-5s lifecycle/cgroup observation change state relative to (1)?
3. Does **explicit** `SuspendActor` still produce `ACTOR_STATE_SUSPENDED` (positive
   control) under the same pin/image?

## Design

| Arm | Idle length | Observation | Workload HTTP | Explicit suspend |
| --- | --- | --- | --- | --- |
| A — minimal | 243 s then 600 s | Lifecycle snapshot only at t=0, mid, end | None after acquire health | No |
| B — instrumented | 243 s | Same 5 s poll as Scenario A | None | No |
| C — mechanism control | n/a | Before/after | None during suspend | **Yes** SuspendActor → ResumeActor |

Separate config / artifact root (never overwrite campaign preserve):

```text
benchmark/configs/scenario_a_substrate_idle_diagnostic.yaml   # optional thin wrapper
research/weeks/week-06-07/artifacts/scenario_a_substrate_idle_diag_<STAMP>/
```

Use the same GHCR digest and Substrate pin `90c70ed…` as the campaign.

## Offline helper

Script: `benchmark/scripts/substrate_idle_diagnostic.sh`

Modes:

- `plan` — print arms and required env (default)
- `dry-run` — validate kubeconfig/scripts without creating actors
- Live modes only when `DIAG_LIVE=1` **and** operator confirms reservation

## Exact resume commands (after authorized reservation)

```bash
# On frontend, with ephemeral SSH + CP ready:
export KUBECONFIG=...   # or SSH to CP
export GIT_SHA=$(git rev-parse HEAD)
export PRESERVE_DIR=$HOME/Agent_Sandbox/research/weeks/week-06-07/artifacts/scenario_a_substrate_idle_diag_$(date -u +%Y%m%dT%H%M%SZ)
export DIAG_LIVE=1
export DIAG_ARMS=A,B,C
# Prefer running on CP:
ssh root@$CP 'bash -s' < benchmark/scripts/substrate_idle_diagnostic.sh
# Then rsync PRESERVE_DIR off-node immediately after each arm.
```

Positive control (arm C) must be labeled
`explicit_suspend_resume_diagnostic` and **excluded** from native-idle tables.

## Success criteria

| Result | Interpretation |
| --- | --- |
| A and B both stay RUNNING | Reinforces category-1 conclusion; instrumentation not causal |
| A suspends, B does not | Instrumentation interference (category 3) — unexpected given docs |
| C fails to suspend | Deployment/API defect (category 5) |
| A suspends without SuspendActor | Product behavior change vs docs — re-pin and re-document |

## Non-goals

- No changes to `scenario_a_ghcr_status_api.yaml`
- No `APPROVE_REPEATS` / 50-run
- No treating arm C as native-idle evidence
