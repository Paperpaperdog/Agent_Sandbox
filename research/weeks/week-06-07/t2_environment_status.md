# T2 — Grid'5000 / Substrate environment status

**Date:** 6 December 2026  
**Host:** `frennes`

## Checks run

| Check | Result |
| --- | --- |
| `oarstat -u bjin` | **No active reservation** |
| Stale `deploy/cluster-enoslib/cp_node_list` | Contains `10.158.36.1` (historical; not validated live) |
| Local Substrate checkout | Missing under `/home/bjin/sandbox-platforms/substrate` and `/root/...` |
| `kubectl` / `docker` on frontend | Not available |
| Disk | `/home` NFS OK; `/tmp` ~14 GiB free on frontend |

## Blocker (actionable)

T2 upstream SWE-perf four-cycle reproduction needs:

1. An active EnOSlib or bare-metal Kubernetes reservation (Ready nodes).
2. Pinned Substrate source checkout + `deploy/substrate` sync (T0 path safety).
3. Worker ability to pull the **digest-pinned** django image **or** an authorized mirror / documented fallback image built from the regenerated trace (must be labeled if digest differs).
4. Counter acceptance before switching the catalog task to `sweperf-django-11099`.

## Suggested next commands (do not run blindly if another job exists)

```bash
# Frontend
oarstat -u
cd ~/Agent_Sandbox
git pull --ff-only origin main
cd deploy/cluster-enoslib
# review 00-config.toml walltime/resources first
source ~/venvs/g5k/bin/activate
# only if no competing interactive job:
# bash 01-deploy.sh && bash 02-prepare.sh
```

On the control plane, follow [`deploy/substrate/TUTORIAL.md`](../../../deploy/substrate/TUTORIAL.md) with an explicit `SUBSTRATE_REPO_ROOT` and `--dry-run` sync first.

## Gate status

- **Not started on live cluster:** no reservation.
- Offline prerequisites (T0 path fixes, T1 15-step inventory) are available to proceed as soon as a cluster exists.
