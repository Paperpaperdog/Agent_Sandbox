# Natalia coordination — final shared Scenario A campaign freeze

**Purpose:** Freeze a common Git SHA, OCI image, config SHA, Python env, and
Fast port-forward proxy setting for cross-stratum aggregate gating. Historical
evidence is preserved; do not rewrite gates.

## Shared freeze (Bingrui ownership — 2026-12-14)

| Item | Frozen value |
| --- | --- |
| **Shared Git SHA (content tip)** | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Prior content tip (superseded) | `55a10e0cddec365694a1b29a03ebe07370225184` |
| Integration ancestor (Natalia Fast) | `fd001a9af8959451aed17bfdee5a7fd5bdb3286d` |
| **Workload image** | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52` |
| linux/amd64 platform manifest | `sha256:18471e60e5192850545f43c0d6c9ed260b1164c37bcf8e56601d1c1469dcd05e` |
| Parent image (historical VM pin) | `…@sha256:6103c724…` (preserved; Dockerfile `FROM` only adds `netcat-openbsd`) |
| **Provenance label** | `ghcr_public_rebuilt_status_api_fast_nc_v1` |
| **Config** | `benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml` |
| **Config SHA-256** | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| Fast `use_server_proxy` | **`true`** (required for `kubectl port-forward` → `/v1/.../proxy/<port>/`; Batch remains `false`) |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Steps / cycles / idle | 15 / 4 / 243 s |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| Python | CPython **3.14.11** |
| Dependency lock | `benchmark/requirements.txt` SHA-256 `2c6f964fec32906a34229a607ef19e8eb008151128807c1f82b117958c19a5c9` |
| `opensandbox` | **1.3.0** (pinned; all 18 lock pins match `.venv-py314`) |
| Offline suite | **176 OK** on CPython 3.14.11 (prior 175 + WorkerPool manifest regression) |
| `APPROVE_REPEATS` | **0** |

Image verification (registry inspect vs live):
[`scenario_a_final_campaign_image_verification_2026-12-14.md`](../../../scenario_a_final_campaign_image_verification_2026-12-14.md).

## Freeze bump — Substrate WorkerPool schema (authorized 2026-12-14)

Live VM smokes on OAR `4386406` at `55a10e0` rejected WorkerPool apply:

```text
strict decoding error: unknown field "spec.template.spec"
```

CRD `workerpools.ate.dev` v1 exposes scheduling on `spec.template` directly
(`nodeSelector`, `resources`, `tolerations`, …). Content tip `44228aa…` maps
the worker pin to `spec.template.nodeSelector` and adds a unit regression for
the exact manifest shape. Workload image, YAML, config SHA, resources, trace,
idle protocol, and acceptance criteria are **unchanged**.

Server-side dry-run (`--dry-run=server --validate=strict`) on the live cluster:
`nodeSelector` on template → OK; nested `template.spec` → rejected.

**Campaign SHA for live matrices:** use content tip `44228aa…`, not a later
docs-only HEAD.

## Provenance label (coordinate with Natalia)

Keep **`ghcr_public_rebuilt_status_api_fast_nc_v1`** on the shared config. Do not
relabel as digest-verified/canonical AR-equivalent. Parent historical label on
`scenario_a_ghcr_status_api.yaml` remains unchanged.

## Fast server-proxy (coordinate with Natalia)

Live Fast cells on OAR `4386202` used `localhost:8080` with `/v1/.../proxy/<port>/`
traffic. Adapter handling:

- YAML `platform.opensandbox_fast.use_server_proxy` is passed through `run.py` →
  `OpenSandboxFastAdapter(**platform_cfg)`.
- Env `OPEN_SANDBOX_USE_SERVER_PROXY` overrides when set to 0/1/true/false.
- Shared final YAML sets **`use_server_proxy: true`** so port-forward Fast
  cells do not depend on an untracked env override.
- `opensandbox_batch.use_server_proxy` stays **`false`** (VM Batch evidence did
  not require the proxy path).

## Historical configs / evidence (do not delete)

| Artifact | Notes |
| --- | --- |
| `benchmark/configs/scenario_a_ghcr_status_api.yaml` (`ed498424…`, image `6103c724…`) | Prior VM freeze; keep |
| Config SHA `2f6afb3e…` | Pre-proxy-YAML image unify; superseded by `9d490e45…` |
| Content tip `55a10e0` | Fast proxy YAML freeze; Substrate smoke blocked on WorkerPool shape |
| Fast clean-SHA `preserve_fast_bm_frozen_20261214T180803Z` | 2/2 PASS on `55a10e0`; `bare_metal_stratum_gate` true (do not rewrite) |
| VM eight-cell tip `ea1e753` | **`PASS_WITH_BATCH_RETRY`**; original `vm_stratum_gate` false |
| Fast bare-metal `preserve_fast_bm_20261214T164926Z` | 2/2 PASS; `bare_metal_stratum_gate` true; recorded `git_sha=ea1e753` (pre-commit) + temp config path |

## Strata remain separate

| Stratum | Platforms | Gate schema |
| --- | --- | --- |
| VM | NP, Substrate, AS, Batch | `scenario_a_stratum_validation_gate_v1` (`stratum=vm`) |
| Bare-metal | OpenSandbox Fast | `scenario_a_stratum_validation_gate_v1` (`stratum=bare_metal`) |

Aggregate gate (`scenario_a_aggregate_campaign_gate_v1`) requires **identical**
committed `git_sha`, image digest, `config_sha256`, trace, idle, and verification
semantics across both stratum gates. Do **not** relax aggregate requirements to
accept historical `6103c724…` VM cells vs `12fbe34d…` Fast cells, or pre-commit
`ea1e753` Fast SHA. Do **not** rewrite historical Fast gates.

## Natalia confirmation / next

Natalia confirmed the shared final configuration (unified `12fbe34d…` image,
provenance `ghcr_public_rebuilt_status_api_fast_nc_v1`, Fast
`use_server_proxy: true`, Batch `false`, CPython 3.14.11 + lock). Freeze bump
`44228aa…` is Substrate-adapter-only.

Remaining coordinated work:

1. ~~Clean-SHA bare-metal Fast 2-cell on `55a10e0` / config `9d490e45…`~~ **DONE
   (2026-12-14, OAR `4386453`, `paradoxe-41`):** **2/2 PASS** with
   `12fbe34d…`, CPython `3.14.11`, `opensandbox==1.3.0`, YAML
   `use_server_proxy: true`. Preserved at
   [`../preserve_fast_bm_frozen_20261214T180803Z/`](../preserve_fast_bm_frozen_20261214T180803Z/)
   (`bare_metal_stratum_gate.json`: `gate_pass: true`). Do **not** rewrite that
   gate. Aggregate still needs matching `git_sha` with the VM tip — coordinate
   whether Fast re-runs on `44228aa…` or aggregate waits on a dual-SHA plan.
2. ~~Unbroken VM eight-cell on content tip `44228aa…`~~ **DONE (2026-12-14, OAR
   `4386406`, matrix `20261214T215125Z`):** **8/8 PASS**,
   `vm_stratum_gate.json` `gate_pass: true`, all cells on worker
   `virtual-158-28-2`. Analysis:
   [`scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md`](../../../scenario_a_vm_eight_cell_analysis_2026-12-14_44228aa.md).
   Preserve: `~/preserve/scenario_a_vm_eight_cell_20261214T172606Z/`.
3. Keep Fast host accounting boundary
   `opensandbox_fast_host_firecracker_process` — do not pool with VM pod cgroups.
4. Do not change campaign source without coordinating both strata.

## Authorization notes

- VM eight-cell resume on OAR `4386406` authorized with this freeze bump.
- `APPROVE_REPEATS=0`; no formal repeats / no Fast under the VM authorization.
- Preserve all PASS / FAIL / `PASS_WITH_BATCH_RETRY` evidence.
