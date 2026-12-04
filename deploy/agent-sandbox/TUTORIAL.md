# Tutorial: SIGs Agent Sandbox

Install the [kubernetes-sigs/agent-sandbox](https://github.com/kubernetes-sigs/agent-sandbox)
controller on a Ready Grid'5000 cluster, then create a sample Sandbox.

## Prerequisites

- Ready Kubernetes (from [`../cluster-enoslib`](../cluster-enoslib) or bare metal)
- `kubectl` and `helm` on the control plane

## Install

```bash
ssh root@<CONTROL_PLANE>
bash /path/to/Agent_Sandbox/deploy/agent-sandbox/install.sh
kubectl get pods -A | grep -i sandbox
kubectl get crd | grep -i sandbox
```

## Smoke

```bash
kubectl apply -f /path/to/Agent_Sandbox/deploy/agent-sandbox/examples/hello-sandbox.yaml
kubectl get sandboxes -A
# follow the example comments for exec / cleanup
```

Record the release/commit pinned by `install.sh` in your PoC notes.
