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
| [`cluster-enoslib/`](./cluster-enoslib) | Fast VM K8s for Substrate / Agent Sandbox / Batch smoke |
| [`cluster-baremetal/`](./cluster-baremetal) | Firecracker / Fast Sandbox (needs `/dev/kvm`, XFS reflink) |

Master walkthrough: [`TUTORIAL.md`](./TUTORIAL.md).

## Quick examples

```bash
# EnOSlib cluster (frontend)
cd ~/Agent_Sandbox/deploy/cluster-enoslib
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh && bash 02-prepare.sh

# Bare-metal OpenSandbox + Firecracker
cd ~/Agent_Sandbox/deploy/opensandbox
bash deploy-all.sh frontend    # then control on the CP

# Agent Sandbox on an existing CP
bash ~/Agent_Sandbox/deploy/agent-sandbox/install.sh

# Substrate on an existing CP
# sync deploy/substrate into the Substrate tree, then:
sudo deploy/substrate/deploy-all.sh
```
