# T0 — Deployment migration audit evidence

**Date:** 6 December 2026  
**Host:** `frennes` (Grid'5000 frontend)  
**Git base:** `39e1f66` + local T0 fixes (not yet pushed at evidence time)

## Scope

Narrow follow-ups from `scenario_a_implementation_plan.md` §T0. No deployment architecture redesign. No live Grid'5000 Substrate redeploy in this step.

## Fixes applied

| Item | Change |
| --- | --- |
| Live path references | Updated `deploy/substrate/TUTORIAL.md`, `DEPLOYMENT.md`, `deploy/cluster-enoslib/DEPLOYMENT.md`, `deploy/cluster-baremetal/03-init-cluster.sh`, `deploy/opensandbox/setup-artifact-store.sh` to current `deploy/agent-sandbox` / `deploy/opensandbox` / `deploy/substrate` paths. |
| Historical references | Left intentional `deploy-k8s-g5k` / `deploy-grid5000` mentions in the Week 6–7 roadmap (migration context only). |
| Repo-root resolution | Added `deploy/substrate/tools/path-safety.sh`; `lib.sh` resolves `<checkout>/deploy/substrate` → two parents when `go.mod` exists; explicit `SUBSTRATE_REPO_ROOT` still preferred; fails closed if ambiguous. |
| Sync destination safety | `sync-to-substrate.sh` accepts checkout root or `.../deploy/substrate`, rewrites to `<checkout>/deploy/substrate`, supports `--dry-run`, rejects relative/unrelated destinations. |
| Regression tests | Added `deploy/substrate/tests/test_path_safety.py`. |

## Offline checks run

```text
find deploy -type f -name '*.sh' -print0 | xargs -0 -n1 bash -n
python3 -m unittest discover -s deploy/substrate/tests -v
# Result: 13 tests OK (path-safety + render-apiserver)
shellcheck: not installed on audit host (skipped)
```

Remaining grep matches for obsolete names are confined to historical roadmap context / the audit command itself.

## Remaining runtime validation (not claimed done)

These require a live reservation and are **T2 / later**, not asserted by T0:

1. Create/reuse a Ready EnOSlib cluster via `deploy/cluster-enoslib`.
2. Clone a pinned Substrate revision onto the control plane.
3. `sync-to-substrate.sh --dry-run` then real sync; confirm destination is `<checkout>/deploy/substrate`.
4. Configure `config.env` with current hosts/IPs; run `deploy-all.sh`.
5. Confirm `go.mod` / `ate-setup` build path via resolved `REPO_ROOT`.
6. Re-run Counter Actor verification; keep logs under `deploy/substrate/.state/` / `.logs/`.

## Gate status

- **Offline T0 gate:** passed (paths updated, root/sync safety fixed and tested, shell syntax clean).
- **Runtime deployment gate:** open — proceed with T1 in parallel; schedule T2 on the next usable reservation.
