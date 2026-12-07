# T2 — Grid'5000 / Substrate environment status

**Updated:** 7 December 2026 (~14:10 CET)  
**Host:** `frennes` → CP `virtual-158-4-1` (`10.158.4.1`)  
**OAR (current):** `4374845` on `paradoxe-46` (walltime 4h from ~13:37 CET)  
**OAR (prior):** `4374535` on `paradoxe-14` (ended Error at 13:08 CET)

## Live cluster

| Check | Result |
| --- | --- |
| Nodes | `virtual-158-4-1` Ready (control-plane), `virtual-158-4-2` Ready |
| Kubernetes | v1.36.2 / containerd 2.3.1 / Cilium |
| Local registry | `10.158.4.1:5000` (`ate-registry/registry` Running) |
| Substrate commit | `90c70ed99d806e449f2061c81c67e1be0adc6e67` (+ Grid'5000 patches) |
| Go used to build `ate-setup` | `go1.27.4` |

## Deploy sequence (evidence)

1. `02-deploy-infrastructure` — storage + registry; containerd v2 `config_path` helper applied on both nodes.
2. `03-apply-source-patches` — kind profile adaptations.
3. `04-deploy-substrate` — `ate-setup` built; `podcertificate-controller` published to local registry.
4. **CTB API gap (fixed):** apiserver initially served only `certificates.k8s.io/v1alpha1` CTB. Extended `render-apiserver.py` runtime-config with `v1beta1/clustertrustbundles` + `v1/clustertrustbundles`; after restart, `kubectl api-resources` showed `clustertrustbundles` on `v1beta1`.
5. **Kubelet projection gap (fixed):** postgres FailedMount `ClusterTrustBundle projection is not supported in static kubelet mode` / PodCertificate `unimplemented`. Enabled kubelet `featureGates` `PodCertificateRequest`, `ClusterTrustBundle`, `ClusterTrustBundleProjection` on both nodes via new `render-kubelet-config.py` (also wired into `01-configure-kubernetes.sh`). After remount, `postgres-0` became `2/2 Ready`.
6. `ate-system` + `atenet` + Counter demo rolled out; `05-verify` passed.

### Counter lifecycle verify (log quote)

```text
[grid5000] Agent Substrate deployment completed
[grid5000] lifecycle verification passed: counter advanced from 1 to 2 (actor=grid5000-counter-check-20261207102009-5457)
[grid5000] test actor left suspended for inspection: grid5000-counter-check-20261207102009-5457
```

State files on CP under `deploy/substrate/.state/`: `last-verify-actor.txt`, `substrate-commit.txt`, `worker-pull-verification.txt` (`SKIPPED`).

## Still blocked for Scenario A workload image

Pinned digest pull with active gcloud account `suzyjin0418@gmail.com` still returns Artifact Registry **403** (`artifactregistry.repositories.downloadArtifacts` denied on `gke-substrate-release`). Path A/B remain blocked without IAM or an authorized mirror. Path C (local rebuild) is the only remaining unblocking route and **must** be labeled `not_digest_verified`.

## Gate status

- **Substrate platform on this reservation:** deploy + Counter acceptance **passed** (with CTB/kubelet fixes recorded above).
- **Native Pod continuous four-cycle:** completed on Path C regen image (`last_completed_step=15`); evidence [`t2_native_pod_four_cycle.md`](t2_native_pod_four_cycle.md). **Not** digest-verified against the pinned AR artifact.
- **Substrate Actor django four-cycle with explicit suspend/resume:** completed on the same Path C regen image; progress preserved across three suspend/resume gaps (`4→8→12→15`). Evidence [`t2_substrate_django_four_cycle.md`](t2_substrate_django_four_cycle.md).
- **Pinned AR digest access:** still **403** without IAM / authorized mirror.
- **Reservation `4374535`:** hit walltime at **13:08 CET** and entered Error; reference driver results from that session were partially lost on CP.
- **Reservation `4374845`:** redeployed Substrate (Counter verify passed); reloaded Path C regen image into local registry; matched Native Pod + Substrate **243 s idle** pilots both **PASSED**; results copied to `artifacts/sweperf-regen-20261207/results/`.
