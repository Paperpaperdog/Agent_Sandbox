# Scenario A five-platform readiness (11 December 2026)

**Full gate platforms** (`benchmark/validation/gate.py` `FULL_CAMPAIGN_PLATFORMS`):
`native_pod`, `substrate`, `agent_sandbox`, `opensandbox_batch`, `opensandbox_fast`
× modes `reference` / `idle` → **10 cells** for `full_campaign_gate`.

**Current live gate:** NP+Substrate 2×2 PASS; `full_campaign_gate=false`
(`preserve_20261211T131105Z/.../validation_gate.json`).

## Readiness matrix

| Platform | Adapter | Offline tests | GHCR / Status API | Reclaim contract | Live validated | Blockers / owners |
| --- | --- | --- | --- | --- | --- | --- |
| native_pod | yes | yes | yes | tri-state pod cgroup | **PASS** ref+idle | — |
| substrate | yes | yes (incl. runsc) | yes | actor Gone + actor dir; worker cgroup ≠ actor | **PASS** ref+idle | Disclose worker-pod accounting |
| agent_sandbox | yes (`52abe8d` lineage) | yes | yes (shim) | Pod NotFound ≠ physical | **No** | **Natalia:** live AS ref+idle on same cluster/config/image; confirm `benchmark` ns |
| opensandbox_batch | **no** (`FUTURE_PLATFORMS`) | no | n/a | n/a | **No** | **Natalia:** adapter + offline tests + 1×ref/1×idle |
| opensandbox_fast | **no** | no | n/a | host reclaim TBD | **No** | **Natalia + Bingrui:** bare-metal KVM/FC/XFS stratum; do not pool with EnOSlib VM three-platform set |

Default matrix `PLATFORMS` today: `native_pod substrate agent_sandbox` only;
future names are **refused** until registered in `benchmark/run.py`.

## Validation procedure (remaining)

1. **Agent Sandbox six-cell path (with Natalia):** same frozen YAML, GHCR digest,
   `GIT_SHA`, `PRESERVE_DIR`, `STOP_ON_FAIL=1`, `REQUIRE_TRACE=1`. Run AS
   reference then idle after NP/Substrate or on agreed shared cluster.
2. **Register OpenSandbox adapters** only when Status API + acceptance contract
   are met; otherwise keep `full_campaign_gate` false.
3. **Environment strata:** document EnOSlib VM vs bare-metal Fast separately;
   never claim a single matched five-architecture dataset if hardware differs.
4. **Gate:** require ten-cell PASS before `APPROVE_REPEATS=1` / 50-run.
5. **Do not weaken** acceptance (ordering, coverage, provenance, reclaim).

## Natalia coordination checklist

- [ ] AS live ref+idle on pinned image `6103c724…` / tip agreed with Bingrui
- [ ] Confirm reclaim fields in acceptance JSON (physical vs logical)
- [ ] Own OpenSandbox Batch/Fast adapter delivery or explicit deferral note
- [ ] Agree whether Fast cells are in-scope for the first `full_campaign_gate`
      or a later stratum

## Provenance caveat

GHCR rebuild is **not** AR-canonical equivalent; keep
`ghcr_public_rebuilt_status_api_v1` labeling on all platforms.
