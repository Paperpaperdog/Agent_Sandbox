# Tutorial: OpenSandbox (Batch + Fast Sandbox)

Two backends share the OpenSandbox API:

1. **BatchSandbox** — Kubernetes Pod backend (works on EnOSlib VMs).
2. **Fast Sandbox** — Firecracker microVMs (needs bare metal + KVM).

Validated Fast Sandbox reference: Rennes `paradoxe`, OpenSandbox/FSB `1.2.0` —
[`../../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md`](../../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md).

---

## A. BatchSandbox (any Ready cluster)

```bash
# control plane
cd /path/to/Agent_Sandbox/deploy/opensandbox
bash install-batch.sh
# API key printed / patched into ConfigMap

kubectl -n opensandbox-system port-forward svc/opensandbox-server 8080:80 &
export OPEN_SANDBOX_API_KEY=...   # from install output
pip install opensandbox
python3 examples/first_sandbox.py
```

---

## B. Fast Sandbox (bare metal)

### B.1 Frontend

```bash
cd ~/Agent_Sandbox/deploy
cp config.env.example config.env   # optional
cd opensandbox
bash deploy-all.sh frontend
```

This runs [`../cluster-baremetal`](../cluster-baremetal) (reserve → kadeploy →
bootstrap → kubeadm + Cilium).

### B.2 Control plane

```bash
CP=$(head -1 ~/Agent_Sandbox/deploy/all_node_list)
scp -r ~/Agent_Sandbox/deploy root@$CP:/root/
ssh root@$CP
export KUBECONFIG=/etc/kubernetes/admin.conf
cd /root/deploy/opensandbox
bash deploy-all.sh control
```

Stages: Helm OpenSandbox+FSB → RustFS artifact store → egress `SandboxPool` →
template / create / exec / destroy smoke.

### Expected smoke

- Template `Succeeded` in `opensandbox-dataplane`
- Guest stdout contains `hello-firecracker`
- `destroyed OK`

---

## Config notes (Fast Sandbox)

1. Server `[kubernetes].namespace` = `opensandbox-dataplane` (same as the Pool).
2. Pool must declare egress `actionHandlers` (server always binds egress).
3. Do not define a `firecracker-state` volume in the pool template.
4. Prefer RustFS on Grid'5000 if Quay MinIO pulls fail.

Knobs: [`../config.env.example`](../config.env.example).
`OPENSANDBOX_REPO_REF` pins the server/controller source ref; it defaults to
`release-1.3.0`. The installer checks out that exact ref before applying the
chart. Keep the Python SDK pin in `benchmark/requirements.txt` separate from
the server/controller ref.
