# Agent Sandbox reference FAIL — scheduling (2026-12-14T132405Z)

Sandbox `benchmark/sweperf-34546e200f` stayed **Pending** for the full 180s ready
timeout. Acquire error:

> Sandbox sweperf-34546e200f did not become Ready within 180s: Pod exists with phase: Pending

Kubernetes FailedScheduling (worker `virtual-158-28-2`, CP tainted):

> 0/2 nodes are available: 1 Insufficient memory, 1 node(s) had untolerated taint(s).

At failure time the worker held OpenSandbox control-plane pods with default chart
requests of **4Gi each**:

- `opensandbox-ingress-gateway` ×2 @ 4Gi request / 8Gi limit
- `opensandbox-server` ×1 @ 4Gi request / 8Gi limit

≈12Gi requests on a ~15.5Gi allocatable worker left insufficient headroom for the
Scenario A Guaranteed 4Gi Agent Sandbox workload. The GHCR image was also only
present on the CP at first matrix start (secondary delay risk).

**Mitigation (live):** scale gateway to 1 replica; patch gateway+server requests to
`512Mi` (limits left at chart defaults); pre-pull image on worker. After relief,
worker requests ≈1098Mi / free ≈14.5Gi; AS+Batch matrices PASS.

**Reproducible install defaults:** see `deploy/opensandbox/install-batch.sh`
(`OPENSANDBOX_GATEWAY_REPLICAS`, `OPENSANDBOX_*_MEMORY_REQUEST`) and
`benchmark/scripts/cluster_capacity_preflight.py`.
