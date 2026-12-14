# cluster-enoslib

Reserve Grid'5000 nodes, create VMs with EnOSlib, install Kubernetes + Cilium.

```bash
cd ~/Agent_Sandbox/deploy/cluster-enoslib
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh
bash 02-prepare.sh
```

Full detail: [`DEPLOYMENT.md`](./DEPLOYMENT.md). Tear down: `bash 03-delete.sh`.

After the cluster is Ready, install a platform from [`../`](../README.md).
