# PoC run record — OpenSandbox + Fast Sandbox

**Date / operator / site:** 23 November 2026 / Bingrui Jin / Rennes (`paradoxe`)  
**Reservation:** OAR `4316064` (`deploy`, `host=2`, walltime `8:00`, start ~19:00 CET)  
**Nodes:** `paradoxe-23.rennes.grid5000.fr`, `paradoxe-24.rennes.grid5000.fr`  
**Git (Agent_Sandbox):** post-`196e474` working tree (bare-metal bootstrap helper added locally)

## Topology and versions

| Item | Value |
|------|-------|
| OS image | `debian13-nfs` via `kadeploy3` |
| Kubernetes | `v1.31.13` (static binaries) + containerd `1.7.24` |
| CNI | Cilium `1.16.6` (`bin_dir=/opt/cni/bin`) |
| OpenSandbox | umbrella Helm chart `1.2.0` from local clone `62a64f0` |
| Fast Sandbox chart | enabled in umbrella; companion images from `opensandbox/fsb-*` |
| State volume | `/dev/sdb` → XFS reflink at `/var/lib/fast-sandbox` (both nodes) |

## Prerequisite checks (both nodes)

| Check | Result |
|-------|--------|
| `/dev/kvm` | present (`kvm_intel`) |
| `/dev/net/tun` | present |
| cgroup | `cgroup2fs` |
| Kernel | `6.12.117+deb13-amd64` (≥ 5.10) |
| XFS reflink on state root | OK (`cp --reflink=always`) |
| `FirecrackerReady` | **True** — `9 checks: 9 pass, 0 warn, 0 fail` |
| Labels | `sandbox.fast.io/kvm=true`, `fast-sandbox.io/firecracker-node=true` |

## Installation outcome

All of the following were **Running** after fix-ups (API key, secure-access keys, registry Secret remount):

- `opensandbox-server`
- `opensandbox-controller-manager`
- `opensandbox-ingress-gateway`
- `fast-sandbox-controller`
- `firecracker-runtime` DaemonSet (2/2 on each node)

CRDs present include `batchsandboxes.sandbox.opensandbox.io` and `sandboxes.sandbox.fast.io` / `sandboxpools.sandbox.fast.io` / `sandboxtemplates.sandbox.fast.io`.

## Verified lifecycle smoke (OpenSandbox Batch path)

Driver: Python SDK `opensandbox` on the control plane with  
`ConnectionConfig(domain="localhost:8080", protocol="http", use_server_proxy=True)` and port-forward to `svc/opensandbox-server`.

| Step | Result |
|------|--------|
| Health `GET /health` | `{"status":"healthy"}` |
| Create sandbox (`python:3.12-slim`) | ID allocated |
| Exec `echo hello-g5k` | stdout `hello-g5k` |
| Exec `python -c 'print(6*7)'` | stdout `42` |
| Destroy | completed; BatchSandbox object observed then cleaned up |

**This proves the OpenSandbox API + BatchSandbox (Pod) backend on this cluster.**

## Fast Sandbox microVM path

| Step | Status |
|------|--------|
| Host/runtime readiness + node labels | **Passed** |
| Artifact store (RustFS as MinIO) | **Passed** — `opensandbox-dataplane/minio`, bucket `sandbox-images`, Secret `sandbox-oss-credentials` |
| `SandboxPool` `firecracker-pool` | **Passed** — 2/2 fastlets Ready with egress sidecar + `actionHandlers` |
| Golden `SandboxTemplate` build | **Passed** — `tpl-3f36f733-00a2-44ca-bbac-9fb55564090f` → `Succeeded` (`native`, ~45s) |
| `create_from_template` → exec → destroy | **Passed** |

Driver: same SDK + port-forward as Batch path. Template image `opensandbox/fsb-sandbox-golden:latest`, publish `s3://sandbox-images/publish`.

| Step | Result |
|------|--------|
| Create from template | `fsb-dadc5b48-6703-41cd-8cc5-3b6829b0917c` (ready after ~25s ping retries) |
| Exec | `hello-firecracker`; guest `Linux sandbox 6.18.36+`; `Debian GNU/Linux 12 (bookworm)` |
| Destroy | `204`; sandbox CR left terminating briefly then cleaned |

**This proves the Firecracker / Fast Sandbox path end-to-end on Grid'5000 bare metal.**

### Config notes that unblocked fsb create

1. Server `[kubernetes].namespace` must be `opensandbox-dataplane` (same NS as the Pool), not the Batch default `opensandbox`.
2. Pool must declare `actionHandlers` / `infraComponents` for `egress` — server always injects an egress binding on create.
3. Do **not** define a `firecracker-state` volume in the pool template; the controller injects it (emptyDir conflicts with the runtime host path).
4. `sandbox-oss-credentials` must exist in the template namespace used for builds.
5. Prefer `POST /v1/templates` (curl or SDK) with a stable port-forward; earlier SDK disconnect was a pf/transport flake, not a build failure.

## Failures and workarounds

1. **Do not mix** interactive `oarsub -I -t deploy` with EnOSlib `01-deploy.sh` (separate reservations). This run used the existing deploy job + `kadeploy3`.
2. Debian 13 `sqv` rejects `pkgs.k8s.io` OpenPGP v3 signatures → installed Kubernetes static binaries from `dl.k8s.io`.
3. containerd default `bin_dir=/usr/lib/cni` vs Cilium in `/opt/cni/bin` → nodes stayed NotReady until `bin_dir` was corrected.
4. Helm namespace ownership / duplicate `[ingress]` TOML / missing API key / missing FastPath secure-access keys / registry Secret created after DaemonSet schedule — fixed by values upgrade + pod restart.
5. MinIO official images unavailable on this network → `rustfs/rustfs:latest` as S3-compatible store.
6. First `create_from_template` returned `FSB::SANDBOX_NOT_FOUND` while server NS ≠ pool NS; after NS patch, `Handler "egress" is not declared by the Pool` until egress sidecar + handlers were added.

## Next actions

1. Capture the same Tier-0 command contract on Native Pod and SIGs Agent Sandbox for comparison.
2. Persist [`deploy/opensandbox`](../../../deploy/opensandbox) automation + tutorial via a normal git commit when ready.
3. Optional: bake MITM CA / OCI registry into the egress pool for policy-heavy e2e (not required for create/exec/destroy).
