# T2 — Grid'5000 / Substrate environment status

**Updated:** 7 December 2026  
**Host:** `frennes`

## Checks run

| Check | Result |
| --- | --- |
| `oarstat -u bjin` | **No active reservation** (rechecked 7 Dec) |
| Stale `deploy/cluster-enoslib/cp_node_list` | Historical `10.158.36.1` — treat as invalid until redeploy |
| Local Substrate checkout | Missing |
| `kubectl` / `docker` on frontend | Not available |
| EnOSlib prerequisites | `~/venvs/g5k` and `~/images/debian13-k8s-large.qcow2` present |
| Offline benchmark code | Driver/verifier/Native Pod adapter skeleton present; Substrate adapter fails closed |

## Blocker (actionable)

T2 upstream SWE-perf four-cycle reproduction still needs an active Ready Kubernetes cluster, then Substrate deploy + image pull path.

## How to start (frontend)

```bash
cd ~/Agent_Sandbox
git pull --ff-only origin main
: > deploy/cluster-enoslib/cp_node_list
: > deploy/cluster-enoslib/all_node_list
cd deploy/cluster-enoslib
# review 00-config.toml (default 03:00:00, paradoxe, 1 server / 2 VMs)
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh
bash 02-prepare.sh
```

Then on the control plane follow [`deploy/substrate/TUTORIAL.md`](../../../deploy/substrate/TUTORIAL.md).

## Gate status

- **Not started on live cluster:** no reservation.
- Offline T0/T1/T4/T5 scaffolding is ready to consume a cluster when one exists.
