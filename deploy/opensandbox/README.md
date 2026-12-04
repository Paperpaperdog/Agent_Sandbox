# opensandbox — BatchSandbox + Fast Sandbox

| Mode | Script | Cluster |
|------|--------|---------|
| BatchSandbox (Pod backend) | `install-batch.sh` | any Ready K8s |
| Fast Sandbox (Firecracker) | `deploy-all.sh` / `install-fsb.sh` … | **bare metal** + KVM |

```bash
# Batch only (control plane)
bash install-batch.sh

# Full Firecracker path
bash deploy-all.sh frontend   # site frontend
bash deploy-all.sh control    # control plane (after scp deploy/)
```

Tutorial: [`TUTORIAL.md`](./TUTORIAL.md). Shared config: [`../config.env.example`](../config.env.example).
