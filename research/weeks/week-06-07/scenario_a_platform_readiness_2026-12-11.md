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
| agent_sandbox | yes (`52abe8d` lineage) | yes | yes (shim) | Pod NotFound ≠ physical | **No** | Live AS ref+idle on same cluster/config/image; confirm `benchmark` ns |
| opensandbox_batch | yes (SDK adapter) | tests added; not yet run here | yes (shim command) | BatchSandbox CR + owned Pods | **No** | Run offline tests, then 1×ref/1×idle |
| opensandbox_fast | yes (template adapter) | tests added; not yet run here | yes (template entrypoint verify) | Fast Sandbox CR NotFound; host guest boundary disclosed | **No** | Prebuild exact template; bare-metal KVM/FC/XFS stratum |

Default matrix `PLATFORMS` today: `native_pod substrate agent_sandbox` only.
The runner also accepts `opensandbox_batch` and `opensandbox_fast` when
explicitly selected; the full campaign gate still requires all five.

## Validation procedure (remaining)

1. **Agent Sandbox six-cell path:** same frozen YAML, GHCR digest,
   `GIT_SHA`, `PRESERVE_DIR`, `STOP_ON_FAIL=1`, `REQUIRE_TRACE=1`. Run AS
   reference then idle after NP/Substrate or on agreed shared cluster.
2. **Validate OpenSandbox adapters** with offline tests, then one reference and
   one idle cell each. Keep `full_campaign_gate` false until both pass.
3. **Environment strata:** document EnOSlib VM vs bare-metal Fast separately;
   never claim a single matched five-architecture dataset if hardware differs.
4. **Gate:** require ten-cell PASS before `APPROVE_REPEATS=1` / 50-run.
5. **Do not weaken** acceptance (ordering, coverage, provenance, reclaim).

## Natalia coordination checklist

- [ ] AS live ref+idle on pinned image `6103c724…` / agreed tip
- [ ] Confirm reclaim fields in acceptance JSON (physical vs logical)
- [ ] Run OpenSandbox Batch/Fast offline tests and live reference/idle cells
- [ ] Agree whether Fast cells are in-scope for the first `full_campaign_gate`
      or a later stratum

## Provenance caveat

GHCR rebuild is **not** AR-canonical equivalent; keep
`ghcr_public_rebuilt_status_api_v1` labeling on all platforms.
