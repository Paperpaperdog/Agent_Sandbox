# Scenario A — OpenSandbox Fast bare-metal live validation analysis (2026-12-14)

**Classification:** `phase=validation`, `repeats=1`, `stratum=bare_metal`. **Not** formal repeated experiments.
Do **not** pool these bare-metal Firecracker measurements with EnOSlib VM stratum cells (Native Pod, Substrate, Agent Sandbox, OpenSandbox Batch), and do **not** enable `APPROVE_REPEATS` until a clean-SHA cross-stratum aggregate gate is authorized.

## Clean-SHA frozen bare-metal validation PASS (`55a10e0`, OAR `4386453`)

Following cross-stratum freeze alignment on commit **`55a10e0cddec365694a1b29a03ebe07370225184`** (`benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`, `use_server_proxy: true` encoded in YAML, CPython `3.14.11` + locked `benchmark/requirements.txt`), a clean-SHA bare-metal 2-cell matrix (`reference` + `idle`) passed **2/2 PASS** with exact frozen provenance:

| Item | Frozen bare-metal run (`…T180803Z`) |
| --- | --- |
| OAR reservation / node | `4386453` (`-t deploy`, `paradoxe-41.rennes.grid5000.fr`, `172.16.101.41`, single-node untainted CP) |
| Git SHA recorded | `55a10e0cddec365694a1b29a03ebe07370225184` (exact frozen content commit, exported via `git archive`) |
| Config / Config SHA-256 | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` / `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Workload image / label | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52` (`ghcr_public_rebuilt_status_api_fast_nc_v1`) |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Python / SDK / stack | CPython **`3.14.11`**, `opensandbox==1.3.0` (18 locked deps, `requirements.txt` `2c6f964f…`), coherent `release-1.2.0` (`62a64f0b…`), `use_server_proxy: true` from YAML (no env override) |
| Scenario A template | `tpl-01177be3-0bef-44e5-80cf-7d7d81809c48` (`phase=Succeeded`, `2 CPU / 4Gi / 2Gi`, `manifestRef=s3://sandbox-images/publish/0a65ea9ab49a815e/manifest.json`) |
| Durable preserve (frontend) | `frennes:~/preserve_fast_bm/fast_bm_frozen_20261214T180803Z/` |
| Research mirror | [`artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/) |
| Stratum gate | [`bare_metal_stratum_gate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json) (`gate_pass: true`, `stratum: bare_metal`, `stratum_complete: true`, `duplicate_cells: []`) |

| Frozen cell (`55a10e0`) | Node / PID | Acquire (s) | First exec (s) | Cleanup (s) | Replay cycles 1–4 (s) | Verify cycles 1–4 (s) | Idle CPU∫ (3 × 243 s) | Idle mem GiB·s (3 × 243 s) | Reclaim |
| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | --- |
| `opensandbox_fast_reference_s1` | `paradoxe-41` / `19633` | 32.991 | 2.141 | 4.984 | 1.489 / 2.826 / 1.369 / 11.560 | 0.446 / 0.707 / 0.718 / 0.726 | n/a | n/a | `logical_deleted=true`, `physically_reclaimed=true`, `process_present=false` |
| `opensandbox_fast_idle_s1` | `paradoxe-41` / `25810` | 2.165 | 3.248 | 4.952 | 2.574 / 2.111 / 1.364 / 2.076 | 0.448 / 0.713 / 0.724 / 0.717 | 0.520 / 0.500 / 0.470 core-s | 38.11 / 53.64 / 53.78 | `logical_deleted=true`, `physically_reclaimed=true`, `process_present=false` |

In `opensandbox_fast_idle_s1`, passive lifecycle recorded `139` `lifecycle_observe` snapshots (`state=Ready`, 0 SDK reconnects), `3 × 243.4 s` idle windows at `1.0 / 1.0` CPU/memory coverage (`46` host `opensandbox_fast_firecracker_proc_ssh` samples/window, `integrals_valid=true`), post-idle transport `0.242 / 0.247 / 0.244 s`, and post-idle checkpoint verification `0.687 / 0.952 / 0.963 s`.

---

## Initial bare-metal run provenance (historical pre-freeze `ea1e753` / `fd001a9`, OAR `4386202`)

| Item | Value |
| --- | --- |
| OAR reservation | `4386202` (`-t deploy`, `paradoxe-58.rennes.grid5000.fr` + `paradoxe-59.rennes.grid5000.fr`, walltime `2:00:00`) |
| Control plane / worker | `paradoxe-58` (`172.16.101.58`) / `paradoxe-59` (`172.16.101.59`) |
| OS / kernel / K8s / CNI | Debian 13 (`debian13-nfs`), kernel `6.12.121+deb13-amd64`, K8s `v1.31.13`, containerd `1.7.24`, Cilium `1.16.6` |
| Bare-metal prerequisites | `/dev/kvm` OK, `/dev/net/tun` OK, `cgroup2fs`, `/dev/sdb` XFS reflink at `/var/lib/fast-sandbox`, `FirecrackerReady=True` (2/2 nodes) |
| OpenSandbox / FSB stack | Coherent `release-1.2.0` (`62a64f0b48cdd6b410f36e53c74dc7559c87719a`), `fsb-fastlet:release-1.2.0`, `fsb-controller:release-1.2.0`, `fsb-firecracker-runtime:release-1.2.0`, `execd:release-1.2.0`, `egress:release-1.2.0`, Python SDK `1.3.1` |
| SandboxPool | `opensandbox-dataplane/firecracker-pool` (`RuntimeReady=True`, 2/2 fastlets, `2 CPU / 4Gi / 512 pids` per sandbox) |
| Scenario A template | `tpl-c2f2a978-9603-4d00-969a-04557cbbae18` (`phase=Succeeded`, `format=native`, `manifestRef=s3://sandbox-images/publish/ef8026aed58a22e6/manifest.json`) |
| Workload image (Fast `+nc` derivative) | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52` (`ghcr_public_rebuilt_status_api_fast_nc_v1`) |
| Trace SHA-256 (verified runtime) | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` (unchanged) |
| Config used at run | `/tmp/scenario_a_ghcr_status_api_fast_nc.yaml` (`config_sha256: 2f6afb3ee7b5f3ce241b7e431bb51a8c1aa523d77f049872ecfe46bf7f34e8a6`); frozen shared `benchmark/configs/scenario_a_ghcr_status_api.yaml` (`ed498424…`) left unchanged |
| Git SHA recorded at run | `ea1e753` (pre-commit working tree carrying the Fast implementation subsequently committed as `fd001a9` on `feat/scenario-a-five-platform-integration-2026-12-14`) |
| Durable preserve (frontend) | `frennes:~/preserve_fast_bm/fast_bm_20261214T164926Z/` |
| Research mirror | [`artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_20261214T164926Z/`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_20261214T164926Z/) |

## Cell outcomes

| Attempt / Cell | Stamp (UTC) | Verdict | Notes |
| --- | --- | --- | --- |
| Golden FSB smoke (`smoke-fsb.sh`) | `…T162306Z` | **PASS** (`SMOKE_OK`) | `tpl-ac5af43f…`, Firecracker guest `Linux sandbox 6.18.36+`, `hello-firecracker`, destroyed cleanly |
| Template build on frozen VM image `6103c724…` | `…T162911Z` | **FAIL** | `tpl-7beea1f5…`: `SANDBOX_STARTUP_FAILED nc_missing` in `opensandbox/fsb-sandboxtemplate-builder:release-1.2.0` |
| Template build on `+netcat-openbsd` derivative `12fbe34d…` | `…T164200Z` | **PASS** | `tpl-c2f2a978…` (`2 CPU / 4Gi / 2Gi`, `phase=Succeeded`) |
| Pre-fix `reference` check #1 | `…T164239Z` | **FAIL** | `create_from_template` rejected underscore metadata key `digest_label` (DNS-label rule) |
| Pre-fix `reference` check #2 | `…T164401Z` | **FAIL** | Completed cycles 1–2 (`[4, 8]`); `A_in_sandbox_django_validator` hit conda base `python3` instead of `testbed`, and host probe missed `cr_uid[:32]` / `sandbox.fast.io/assignment` |
| **`opensandbox_fast_reference_s1`** (final) | `…T164926Z` | **PASS** | `exit_code=0`, 4/4 cycles, 4/4 verifies, 5/5 host samples, `physically_reclaimed=true` |
| **`opensandbox_fast_idle_s1`** (final) | `…T164926Z` | **PASS** | `exit_code=0`, 4/4 cycles, 7/7 verifies, 139 passive lifecycle obs, 3×243.4 s idle, coverage `1.0`, `physically_reclaimed=true` |

Both final cells passed under strict acceptance (`verdict_counts: {PASS: 2, FAIL: 0, BLOCKED: 0}`), emitting:
- [`validation_gate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_20261214T164926Z/validation_gate.json) (`gate_pass: true`, `full_campaign_gate: false`)
- [`bare_metal_stratum_gate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_20261214T164926Z/bare_metal_stratum_gate.json) (`schema: scenario_a_stratum_validation_gate_v1`, `stratum: bare_metal`, `gate_pass: true`, `stratum_complete: true`)

## Key empirical finding: Fast Sandbox OCI portability requirement (`nc_missing`)

When building a Firecracker template from the frozen shared image `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…` (which ran unmodified on Native Pod, Substrate, Agent Sandbox, and OpenSandbox Batch), `opensandbox/fsb-sandboxtemplate-builder:release-1.2.0` converted the rootfs but aborted during the Firecracker `snapshot stage`:

```text
snapshot stage failed: guest init startup failed: SANDBOX_STARTUP_FAILED nc_missing
```

Inspection of the builder binary (`/usr/local/bin/sandboxtemplate-builder`) confirmed that Fast Sandbox's guest init unconditionally requires `nc` before any readiness probe or `execd` ping (`127.0.0.1:44772`):

```sh
if ! command -v nc >/dev/null 2>&1; then
  echo "SANDBOX_STARTUP_FAILED nc_missing"
  exit 1
```

To unblock bare-metal validation without modifying `/status_api_shim.py`, `/trace.json` (`67e2693c…`), or `/testbed`, we built a minimal derivative ([`Dockerfile.status-api-fast-nc`](../../../benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc)) installing **only `netcat-openbsd`** on top of `6103c724…`, published as `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52`. The frozen shared config `benchmark/configs/scenario_a_ghcr_status_api.yaml` was intentionally left untouched pending joint digest coordination with the VM stratum.

## Compact latencies and idle integrals (bare-metal PASS cells)

| Cell | Node / Firecracker PID | Acquire (s) | First exec (s) | Cleanup (s) | Idle CPU∫ (3 × 243 s) | Idle mem GiB·s (3 × 243 s) |
| --- | --- | ---: | ---: | ---: | --- | --- |
| `opensandbox_fast_reference_s1` | `paradoxe-59` / `52160` | 23.425 | 2.171 | 4.856 | n/a | n/a |
| `opensandbox_fast_idle_s1` | `paradoxe-58` / `62018` | 3.086 | 2.156 | 4.912 | 0.48 / 0.50 / 0.47 core-s | 40.32 / 55.16 / 55.46 |

- **Acquire split:** `reference` (`23.425 s`) landed on `paradoxe-59` (cold snapshot pull from RustFS/P2P cache), while `idle` (`3.086 s`) landed on `paradoxe-58` where the snapshot was already cached.
- **Cleanup:** `~4.86–4.91 s` for SDK destroy + `sandboxes.sandbox.fast.io` CR NotFound + confirmed host Firecracker process and jail directory removal.

### Per-cycle replay / verify and post-idle timing (seconds)

| Cell | Replay cycles 1–4 | Verify cycles 1–4 | Post-idle transport | Post-idle ckpt verify |
| --- | --- | --- | --- | --- |
| `opensandbox_fast_reference_s1` | 1.503 / 2.811 / 1.364 / 2.076 | 0.447 / 0.716 / 0.715 / 0.714 | n/a | n/a |
| `opensandbox_fast_idle_s1` | 1.484 / 2.100 / 1.367 / 2.085 | 0.445 / 0.716 / 0.710 / 0.715 | 0.249 / 0.249 / 0.247 | 0.695 / 0.955 / 0.957 |

## Lifecycle, host accounting boundary, and physical reclaim

| Property | Observed behavior on `paradoxe-58/59` |
| --- | --- |
| **CR placement metadata** | `metadata.annotations["sandbox.fast.io/assignment"]` JSON (`nodeName`, `fastletName`, `runtimeInstanceID`) + `status.placement` |
| **Host Firecracker process** | `/firecracker --id <cr_uid[:32]> ...` running inside the shared `fastlet` pod container cgroup (`dedicated_cgroup=false`); jail directory at `/var/lib/fast-sandbox/firecracker/jails/firecracker/<cr_uid[:32]>` |
| **Resource accounting boundary** | **`opensandbox_fast_host_firecracker_process`** (`source: opensandbox_fast_firecracker_proc_ssh`, `cpu_usage_seconds_estimate: false`): per-VMM cumulative `(utime + stime) / CLK_TCK` from `/proc/<pid>/stat` + host `VmRSS` (and `Pss`) over SSH — avoids contaminating VM measurements with the shared `fastlet` pod cgroup |
| **Idle measurement coverage** | `cpu_coverage_ratio = 1.0`, `memory_coverage_ratio = 1.0`, `46` host samples per 243 s window (`idle_measured_seconds: 243.43 / 243.43 / 243.42 s`) |
| **Passive idle lifecycle** | `transport_paused: 3`, `139` `lifecycle_observe` events (`passive=true`, `source=kubernetes_fast_sandbox_cr_and_host`, `state=Ready`, `host_vm_alive=true`, 0 SDK reconnects, 0 auto-suspensions with `idle_policy: none`) |
| **Physical reclaim** | `logical_deleted: true` (CR NotFound) **and** `physically_reclaimed: true` (`process_present: false`, `vm_state_dir_present: false` verified on `paradoxe-59` and `paradoxe-58`) |

**Accounting boundary caveat:** Fast host VMM process integrals (`~40–55 GiB·s` over 243 s, corresponding to ~170–234 MiB host RSS for a 4 GiB Firecracker guest) measure the Firecracker hypervisor process on bare metal and are **not** directly poolable with EnOSlib VM pod-cgroup integrals (`Native Pod` / `Agent Sandbox` / `Batch` / `Substrate`).

## Bare-metal deployment and adapter fixes landed (`fd001a9`)

Every issue hit during the live deployment was fixed and verified:

1. **`deploy/cluster-baremetal/02-bootstrap-node.sh`:** Reformat `$XFS_DEVICE` with `mkfs.xfs -f -m reflink=1,crc=1` whenever `blkid` reports a non-XFS filesystem (both `paradoxe` nodes initially had leftover `ext4` on `/dev/sdb`).
2. **`deploy/opensandbox/install-fsb.sh`:** Adopt pre-created namespaces for Helm (`app.kubernetes.io/managed-by=Helm` + release annotations) and remove duplicate `[ingress]` / `[ingress.secure_access]` TOML block injected alongside chart gateway values.
3. **`deploy/opensandbox/setup-artifact-store.sh`:** `chown -R 10001:10001` on `${FSB_MOUNT}/minio` for `rustfs/rustfs:latest` and add `-l app.kubernetes.io/name=firecracker-runtime` pod restart selector.
4. **`deploy/opensandbox/apply-sandbox-pool.sh`:** Parameterize `POOL_SANDBOX_CPU`, `POOL_SANDBOX_MEMORY`, `POOL_SANDBOX_PIDS`, and fastlet limits for Scenario A (`2 CPU / 4Gi / 512 pids`).
5. **`benchmark/scripts/build_opensandbox_fast_template.py`:** Honor `resources.disk`, insert repo root into `sys.path`, and truncate `trace_sha256` metadata label to 32 chars (≤63-char K8s label limit).
6. **`benchmark/adapters/opensandbox_fast.py` & `benchmark/tests/test_opensandbox_fast.py`:** Implemented passive CR+host lifecycle, host Firecracker CPU/memory sampling, tri-state physical reclaim, `sandbox.fast.io/assignment` + `cr_uid[:32]` discovery, `testbed` conda Python for in-sandbox Django verification, DNS-label-safe metadata, and `OPEN_SANDBOX_DOMAIN` / `OPEN_SANDBOX_USE_SERVER_PROXY` env overrides (**20/20 offline unit tests passing**).

## Status before aggregate campaign gate

To authorize `scenario_a_aggregate_campaign_gate_v1` (and later `APPROVE_REPEATS`):

1. **Shared freeze & digest alignment — DONE (`55a10e0`):** Both strata unified on `12fbe34d…` (`+netcat-openbsd`, `FROM 6103c724…`) via [`benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`](../../../benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml) (`config_sha256: 9d490e45…`, Fast `use_server_proxy: true`, Batch `false`, CPython `3.14.11` + `opensandbox==1.3.0`), preserving historical `scenario_a_ghcr_status_api.yaml` (`6103c724…`).
2. **Clean-SHA bare-metal stratum gate — DONE (`preserve_fast_bm_frozen_20261214T180803Z`):** [`bare_metal_stratum_gate.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json) passed (`gate_pass: true`, `stratum_complete: true`) on exact commit `55a10e0` with `config_sha256: 9d490e45…` and CPython `3.14.11`.
3. **Remaining before `aggregate_campaign_gate.json`:** Complete the unbroken 8-cell VM stratum matrix (`vm_stratum_gate.json`, `gate_pass: true`) on the same frozen commit `55a10e0` + `9d490e45…` + `12fbe34d…`. Keep `APPROVE_REPEATS=0` until the aggregate gate passes and explicit authorization is given.
