# Formal VM prep status report — 2026-12-15

## Verdict

| Item | Status |
| --- | --- |
| Tools tip `e22140b` | **OK** (verified) |
| Execution worktree `44228aa` | **OK** at `/home/bjin/exec-vm-44228aa` |
| Original gate hashes | **OK** BM `d3e8b720…` / VM `d562b37d…` |
| OAR reservation | **`4386977`** submitted (12h) |
| OAR state | **Waiting** — scheduled start **2026-12-16 09:02:01** |
| EnOSlib deploy | **In progress / blocked on OAR start** |
| Platform install / smoke | **Pending** (orchestrator waiting) |
| Host Python 3.14.11 + lock | **Pending** (on CP after deploy) |
| Aggregate auth dry-run on CP | **Pending** |
| Formal 40-session matrix | **Not launched** (`APPROVE_REPEATS=0`) |

**Remaining blocker for live prep today:** paradoxe capacity — job is FIFO-scheduled
to start tomorrow morning. Orchestrator PID is waiting on deploy and will continue
automatically when the reservation becomes Running.

## OAR

```text
Job:        4386977
Name:       rennes-paradoxe-bjin-00
Walltime:   12:00:00
Queue:      default
State:      Waiting
Scheduled:  2026-12-16 09:02:01
Resources:  paradoxe /nodes=1 + slash_22
```

Remaining walltime once Running: **12:00:00** from start. Prep estimate ~3–4 h;
formal 40-session estimate ~5.3 h — **do not** start formal matrix unless ≥6.5 h remain.

## Paths

| Item | Path |
| --- | --- |
| Evidence | `research/.../formal_vm_prep_20261215T092022Z/` |
| Preserve | `/home/bjin/preserve/scenario_a_formal_vm_prep_20261215T092022Z/` |
| Execution worktree | `/home/bjin/exec-vm-44228aa` |
| Tools | `/home/bjin/Agent_Sandbox` @ `e22140b` |
| Protocol | `FORMAL_VM_40_SESSION_PROTOCOL.md` |
| Orchestrator | `orchestrate_formal_vm_prep.sh` (no formal matrix) |

## Exact formal matrix command

See `FORMAL_VM_40_SESSION_PROTOCOL.md` (requires prep PASS + human
`APPROVE_REPEATS=1`).

## Estimated experiment duration

| Basis | Value |
| --- | --- |
| Prior 8-cell (`20261214T215125Z`) | 52.8 min |
| 40 sessions (×5) | ~4.4 h |
| +20% contingency | **~5.3 h** |

## Approvals held

- No formal repeats launched
- `APPROVE_REPEATS` remains **0**
- Frozen runtime / gates not rewritten
