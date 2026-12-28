# Tutorial index — four platforms on Grid'5000

This is the entry point. Every platform assumes a **Ready Kubernetes cluster**.
Pick a cluster path, then a platform tutorial.

---

## Step 0 — Choose a cluster

| Goal | Cluster path | Doc |
|------|--------------|-----|
| Daytime VM K8s (weekday 09:00–19:00 Paris time, `-t day`) | `cluster-enoslib-day` (`02:00:00` default, auto-clamps to `18:55`) | [`cluster-enoslib-day/DEPLOYMENT.md`](./cluster-enoslib-day/DEPLOYMENT.md) |
| Standard VM K8s (defaults to `-t day` / `02:00:00`, auto-clamps to `18:55`; edit `00-config.toml` for longer after-17:00/weekend runs) | `cluster-enoslib` (`02:00:00` default) | [`cluster-enoslib/DEPLOYMENT.md`](./cluster-enoslib/DEPLOYMENT.md) |
| OpenSandbox + Fast Sandbox (Firecracker) | Bare metal (`deploy` + kadeploy, `G5K_TIME_WINDOW=auto`) | [`cluster-baremetal/README.md`](./cluster-baremetal/README.md) |

> **Grid'5000 Usage Policy:** `deploy/g5k_policy.py` prevents accidental weekday `09:00`/`19:00` boundary crossings in Europe/Paris time and auto-trims daytime runs to `18:55` (set `G5K_AUTO_CLAMP_DAY=0` to abort instead). Check `usagepolicycheck -t` after submitting, release jobs as soon as you finish, and never run VS Code Remote or AI agents on Grid'5000 frontends.

### EnOSlib (frontend)

```bash
ssh -J <login>@access.grid5000.fr <login>@rennes
cd ~/Agent_Sandbox/deploy/cluster-enoslib
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh   # already sources 02-prepare.sh automatically at the end
ssh -i .ephemeral_ssh/id_ed25519_reservation root@$(cat cp_node_list)   # or the printed CP IP
kubectl get nodes
```

### Bare metal (frontend)

```bash
cd ~/Agent_Sandbox/deploy
cp config.env.example config.env   # optional
cd opensandbox
bash deploy-all.sh frontend
# then scp deploy/ to the control plane (script prints the commands)
```

---

## The four platforms

### 1. SIGs Agent Sandbox

Controller + Sandbox / SandboxClaim (+ optional WarmPool).

→ [`agent-sandbox/TUTORIAL.md`](./agent-sandbox/TUTORIAL.md)

### 2. OpenSandbox BatchSandbox

OpenSandbox HTTP API with Kubernetes Pod backend.

→ [`opensandbox/TUTORIAL.md`](./opensandbox/TUTORIAL.md) (Batch section)

### 3. OpenSandbox + Fast Sandbox

Same API, Firecracker guests via FastPath / SandboxPool (needs bare metal + KVM).

→ [`opensandbox/TUTORIAL.md`](./opensandbox/TUTORIAL.md) (Fast Sandbox section)

### 4. Agent Substrate

Actors, WorkerPool, Counter suspend/resume acceptance.

→ [`substrate/TUTORIAL.md`](./substrate/TUTORIAL.md)

---

## Suggested order for a new reservation

1. Bring up a cluster (EnOSlib for most; bare metal if you need Firecracker).
2. Native Pod smoke (`kubectl run` / `kubectl exec`) — baseline, no installer.
3. Agent Sandbox install + example CR.
4. OpenSandbox Batch install + `examples/first_sandbox.py`.
5. If on bare metal with KVM: Fast Sandbox `deploy-all.sh control`.
6. Substrate `deploy-all.sh` on a Ready cluster.

PoC evidence for OpenSandbox + Fast Sandbox:
[`../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md`](../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md).
