# cluster-enoslib-day

Reserve Grid'5000 nodes (daytime `-t day` default), create VMs with EnOSlib, install Kubernetes + Cilium.

```bash
cd ~/Agent_Sandbox/deploy/cluster-enoslib-day
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh   # already sources 02-prepare.sh at the end
```

Full detail: [`DEPLOYMENT.md`](./DEPLOYMENT.md). Tear down: `bash 03-delete.sh`.

After the cluster is Ready, install a platform from [`../`](../README.md).
