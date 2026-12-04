# cluster-baremetal

OAR **deploy** job + `kadeploy3` + kubeadm + Cilium on bare metal (for KVM /
Fast Sandbox). Shared config: [`../config.env.example`](../config.env.example).

```bash
export OAR_JOB_ID=   # set after 01, or use opensandbox/deploy-all.sh frontend
bash 01-reserve-and-kadeploy.sh
export OAR_JOB_ID=$(cat ../oar_job_id)
bash 02-bootstrap-all.sh
bash 03-init-cluster.sh
```

Usually invoked via [`../opensandbox/deploy-all.sh frontend`](../opensandbox/deploy-all.sh).
