# Formal VM prep status report — updated 2026-12-15T11:23:22+01:00

## Verdict (policy-compliant reschedule)

| Item | Status |
| --- | --- |
| Previous OAR `4386977` | **Cancelled** (was Waiting; crossed weekday 19:00) |
| Replacement OAR | **`4387115`** |
| Job type | **`night`** (+ EnOSlib postpone/deadline) |
| Walltime | **12:00:00** (43200 s) |
| Authorized window | postpone **2026-12-15 19:00** → deadline **2026-12-16 09:00** Europe/Paris |
| Scheduled start | **no prediction yet** (Waiting; OAR has not assigned a start) |
| Policy guard | Natalia `248cab8` + explicit `job_type=["night"]`; `G5K_ALLOW_QUEUED_WINDOW=1`; **no** `G5K_SKIP_POLICY_CHECK` |
| Day config inheritance | Avoided (night uses `deploy/cluster-enoslib`, not 2h day) |
| Execution SHA | `44228aa` (unchanged) |
| Tools SHA | `e22140b` (unchanged) |
| Deploy revision | `248cab8` + night `job_type` pin |
| Harden baseline | `677f0fe` |
| Gates | Byte-identical (BM/VM/aggregate) |
| Live preflight | **Pending** OAR Running |
| Formal matrix | **Not launched** (`APPROVE_REPEATS=0`) |

## Cancellation

- Stopped waiting EnOSlib-day deploy + prep orchestrator for `4386977`.
- `oardel 4386977` → state **Error**/gone.
- Confirmed no other active bjin jobs before replacement.

## New reservation

```text
Job:        4387115
Name:       rennes-paradoxe-bjin-00
Queue:      default
State:      Waiting
Types:      night, origin=enoslib_g5k, postpone=2026-12-15 19:00:00, deadline=2026-12-16 09:00:00
Request:    paradoxe nodes=1 + slash_22, walltime=12:00:00
```

If OAR assigns start at 19:00, end is 07:00 (entirely inside night window).  
**Blocker until prediction:** `scheduled_start` is currently unset; do not assume 19:00 start until OAR predicts/assigns.

## Grid'5000 policy / quota

- Official policy: weekday 09:00–19:00 day; 19:00–09:00 night; no weekday boundary crossing; ≤14h outside weekends; daytime core-hour cap ≈ 2h × all cluster cores (paradoxe 6656h/day).
- `usagepolicycheck -t` after cancel: historical Dec 10 boundary note remains; Dec 16 `4386977` violation cleared from active schedule.
- New `4387115` not flagged as boundary-crossing.
- Recent daytime paradoxe use ≪ daily allowance (1–7% on recent days).

## Preparation process

| Process | Status |
| --- | --- |
| EnOSlib night deploy | Running; waiting on OAR `4387115` |
| Hardened orchestrator | Restarted; waiting on deploy |
| CP git / Python / smokes / auth | Pending host availability |

## Earliest safe formal launch

Only after `PREP_COMPLETE_AWAITING_APPROVE_REPEATS` **and** ≥6.5 h remaining inside the night window **and** explicit `APPROVE_REPEATS` authorization. Soft ceiling: deadline 09:00 − 0; if prep finishes late, report insufficient walltime rather than launching.

## Approvals held

- `APPROVE_REPEATS=0`
- No formal 40-session matrix
- No validation-cell rerun / gate regeneration
