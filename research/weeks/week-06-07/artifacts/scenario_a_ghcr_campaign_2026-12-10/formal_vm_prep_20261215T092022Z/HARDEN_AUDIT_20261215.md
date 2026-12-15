# Prep orchestration harden audit — 2026-12-15

OAR **4386977** kept (no duplicate). Deploy PID left waiting. Orchestrator restarted on hardened script.

## Fixes applied (`orchestrate_formal_vm_prep.sh`)

| Item | Change |
| --- | --- |
| Git on CP | Materialize **clean full clones** under `cp_sync_trees/{exec,tools}` with real `.git` dirs + objects; refuse linked-worktree `.git` files; verify `rev-parse`, `cat-file`, clean status on CP |
| Python `-c` quoting | Nested single quotes → double-quoted `-c` with inner `'python'` |
| Batch smoke | Validated `SandboxSync.create(..., resource=resource_requests=...)`; discover Pod via BatchSandbox **ownerReferences**; require placement + requests/limits; require cleanup; **fail closed** if inspect missing |
| Durable preserve | Write probe on CP; rsync + compare SHA-256 on frontend; mismatch → fail |
| Soft rsync | Critical preserve/auth/preflight rsyncs no longer `|| true` |
| PREP_COMPLETE | Emitted only if checks pass **and** OAR remaining walltime ≥ **6.5 h**; else `PREP_PASSED_BUT_INSUFFICIENT_WALLTIME` |
| Formal stop policy | `run_controlled_matrix_formal_vm.sh` aborts on preserve (13) / reclaim / infra; ordinary workload FAIL may continue; failures keep `__attemptN` dirs |

## Not modified

- Frozen benchmark runtime / adapters / original gates
- `APPROVE_REPEATS` (remains 0)
- Formal matrix (not launched)
- OAR reservation (single job 4386977)

## Process state after restart

| Process | Status |
| --- | --- |
| OAR 4386977 | Waiting → 2026-12-16 09:02:01 |
| EnOSlib deploy | Still running (same PID) |
| Orchestrator | Restarted on hardened script; waiting on deploy |
