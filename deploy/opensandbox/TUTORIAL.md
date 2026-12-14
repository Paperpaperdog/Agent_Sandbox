# Tutorial: OpenSandbox (Batch + Fast Sandbox)

Two backends share the OpenSandbox API:

1. **BatchSandbox** — Kubernetes Pod backend (works on EnOSlib VMs).
2. **Fast Sandbox** — Firecracker microVMs (needs bare metal + KVM).

Validated Fast Sandbox references:
- Tier-0 PoC (23 Nov 2026, Rennes `paradoxe`, OpenSandbox/FSB `1.2.0`): [`../../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md`](../../research/weeks/week-03/poc-run-2026-11-23-opensandbox-fast.md)
- Scenario A bare-metal live validation PASS (14 Dec 2026, OAR `4386202`, `paradoxe-58/59`, coherent `release-1.2.0`): [`../../research/weeks/week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md`](../../research/weeks/week-06-07/scenario_a_fast_baremetal_validation_analysis_2026-12-14.md)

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
4. Prefer RustFS on Grid'5000 if Quay MinIO pulls fail (`setup-artifact-store.sh` sets `chown 10001:10001` on `${FSB_MOUNT}/minio`).
5. **Coherent `release-1.2.0` stack:** for validated Fast Sandbox deployments, set `OPENSANDBOX_REPO_REF=release-1.2.0` in `deploy/config.env` to match the `release-1.2.0` fastlet/egress/execd images (do not mix `release-1.3.0` chart sources with `release-1.2.0` images without explicit compatibility checks).
6. **Scenario A `SandboxPool` sizing:** override pool capacity in `deploy/config.env` before `apply-sandbox-pool.sh` (e.g., `POOL_SANDBOX_CPU=2`, `POOL_SANDBOX_MEMORY=4Gi`, `POOL_SANDBOX_PIDS=512`, `FASTLET_CPU_LIMIT=8`, `FASTLET_MEMORY_LIMIT=16Gi`, `SNAPSHOT_SPILL_SIZE=8Gi`).
7. **OCI image requirement (`nc`):** `opensandbox/fsb-sandboxtemplate-builder:release-1.2.0` guest init requires `netcat-openbsd` (`nc`) inside the target container image (`SANDBOX_STARTUP_FAILED nc_missing` if absent). For Scenario A, see `benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc`.
8. **Host SSH & port-forward for Scenario A:** configure passwordless root SSH from the control plane to all Firecracker nodes (for host VMM process CPU/memory and physical reclaim probes), and pass `OPEN_SANDBOX_USE_SERVER_PROXY=1` when accessing `opensandbox-server` via `kubectl port-forward`.

Knobs: [`../config.env.example`](../config.env.example).
Keep the Python SDK pin in `benchmark/requirements.txt` separate from the
server/controller `OPENSANDBOX_REPO_REF`.
