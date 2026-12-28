# deploy — Grid'5000 sandbox platforms

One directory for **cluster bootstrap** and the **four platforms** used in this
study. Copy `config.env.example` → `config.env` when you need non-default knobs.

```
deploy/
├── cluster-enoslib/     # EnOSlib VMs → Kubernetes
├── cluster-baremetal/   # OAR deploy + kadeploy → bare-metal Kubernetes
├── agent-sandbox/       # SIGs Agent Sandbox
├── opensandbox/         # OpenSandbox BatchSandbox + Fast Sandbox (Firecracker)
└── substrate/           # Agent Substrate
```

## Platforms

| Platform | Path | Needs | Tutorial |
|----------|------|-------|----------|
| **SIGs Agent Sandbox** | [`agent-sandbox/`](./agent-sandbox) | Ready cluster | [`agent-sandbox/TUTORIAL.md`](./agent-sandbox/TUTORIAL.md) |
| **OpenSandbox (Batch)** | [`opensandbox/install-batch.sh`](./opensandbox/install-batch.sh) | Ready cluster | [`opensandbox/TUTORIAL.md`](./opensandbox/TUTORIAL.md) |
| **OpenSandbox + Fast Sandbox** | [`opensandbox/`](./opensandbox) | Bare-metal KVM cluster | [`opensandbox/TUTORIAL.md`](./opensandbox/TUTORIAL.md) |
| **Agent Substrate** | [`substrate/`](./substrate) | Ready cluster | [`substrate/TUTORIAL.md`](./substrate/TUTORIAL.md) |

Native Kubernetes Pod is the baseline: after either cluster path is Ready, use
`kubectl` only (no installer). See the master tutorial.

## Cluster first

| Path | When to use |
|------|-------------|
| [`cluster-enoslib-day/`](./cluster-enoslib-day) | Daytime VM K8s (`job_type = ["day"]`, default `02:00:00`, auto-clamps before 19:00 Paris time) |
| [`cluster-enoslib/`](./cluster-enoslib) | VM K8s (now defaults to daytime `job_type = ["day"]`, `02:00:00`, auto-clamping before 19:00; adjust `00-config.toml` intentionally for longer after-17:00/weekend runs) |
| [`cluster-baremetal/`](./cluster-baremetal) | Firecracker / Fast Sandbox (needs `/dev/kvm`, XFS reflink; auto-clamps daytime runs before 19:00 via `g5k_policy.py`) |

**Grid'5000 Usage Policy guardrails ([`g5k_policy.py`](./g5k_policy.py)):** all reservation entrypoints enforce Europe/Paris `09:00`/`19:00` boundaries (including the `>= 17:00` same-day exception and the 14 h non-weekend cap) before submitting OAR/EnOSlib jobs. Always run `usagepolicycheck -t` on the frontend and release jobs (`oardel` / `03-delete.sh`) immediately when finished. Never run VS Code Remote-SSH or AI agents directly on Grid'5000 frontends.

Master walkthrough: [`TUTORIAL.md`](./TUTORIAL.md).

## Quick examples

```bash
# EnOSlib cluster (frontend) — 01-deploy.sh already sources 02-prepare.sh at the end
cd ~/Agent_Sandbox/deploy/cluster-enoslib
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh

# Bare-metal OpenSandbox + Firecracker
cd ~/Agent_Sandbox/deploy/opensandbox
bash deploy-all.sh frontend    # then control on the CP

# Agent Sandbox on an existing CP
bash ~/Agent_Sandbox/deploy/agent-sandbox/install.sh

# Substrate on an existing CP
# sync deploy/substrate into the Substrate tree, then:
sudo deploy/substrate/deploy-all.sh
```
