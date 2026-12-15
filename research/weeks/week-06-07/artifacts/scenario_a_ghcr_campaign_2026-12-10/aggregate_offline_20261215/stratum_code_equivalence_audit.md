# Scenario A stratum code-equivalence audit (implemented)

**Generated (UTC):** 2026-12-15T09:06:28Z
**Equivalence policy:** `scenario_a_stratum_code_equivalence_v1`
**Verification-tool Git SHA:** `af9fdf01db0c09be870463b1cef497df88e5e98d`

This report documents Natalia-approved stratum-specific code equivalence
and the offline aggregate campaign gate. Original stratum gates were
**not** rewritten. Experiments were **not** re-run.
`APPROVE_REPEATS` remains **0** / false.

## 1. Preserved original gates (byte-for-byte)

| Gate | Experimental SHA | File SHA-256 |
| --- | --- | --- |
| bare_metal_stratum_gate.json | `55a10e0cddec365694a1b29a03ebe07370225184` | `d3e8b720f57c514a1e0179dfbee0136db866b2590b71f78f06dc6558335ab629` |
| vm_stratum_gate.json | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` | `d562b37dbcdc7403737e977e9a633b959fadf3c429b8a364eb75681b39663ca7` |

## 2. Distinguishing SHAs

| Role | SHA |
| --- | --- |
| Experimentally validated Fast / bare-metal | `55a10e0cddec365694a1b29a03ebe07370225184` |
| Experimentally validated VM | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Aggregate verification-tool commit | `af9fdf01db0c09be870463b1cef497df88e5e98d` |

Experiments ran on the experimentally validated SHAs only.
The verification-tool SHA identifies the offline builder/verifier
commit and must not be described as an experimental execution SHA.

## 3. Git-object equivalence

- Live ok: **True**
- Ancestry verified: **True**
- Reasons: `[]`

### Changed paths

| Status | Path | Class | git blob older | git blob newer |
| --- | --- | --- | --- | --- |
| M | `benchmark/adapters/substrate.py` | runtime | `cc4dedf39758` | `5ae566daa254` |
| M | `benchmark/tests/test_workload_launch.py` | test | `7aa4a304503f` | `332aa54b0080` |
| M | `research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261214T154720Z/NATALIA_SHARED_BENCHMARK_FREEZE.md` | docs | `5100391ee8b0` | `02563d19e679` |
| M | `research/weeks/week-06-07/scenario_a_five_platform_live_campaign_plan_2026-12-14.md` | docs | `09fe4d4dbf82` | `3e0e383f5d2b` |

### Permitted deltas

- **Runtime (only):** `benchmark/adapters/substrate.py` — WorkerPool
  `template.nodeSelector` schema correction (no Fast/shared delta).
- **Regression test:** `benchmark/tests/test_workload_launch.py`
  (`test_workerpool_manifest_pins_node_selector_on_template`).
- **Docs:** paths under `research/`.

Any other addition, deletion, rename, mode change, Fast adapter,
shared driver/config/lock/acceptance/measurement change fails closed.

## 4. Acceptance and reclaim

- Acceptance bundle ok: **True**
- Reasons: `[]`

## 5. Runtime environment evidence

- Runtime ok: **True**
- Reasons: `[]`

CPython and `opensandbox` SDK versions were taken from preserved
run metadata / acquire events, not invented from the lock file alone.

## 6. Aggregate gate

- Schema: `scenario_a_aggregate_campaign_gate_v1_equivalence`
- Provenance policy: `stratum_specific_code_equivalence_v1`
- gate_pass: **True**
- approve_repeats: **False**
- Reasons: `[]`

## 7. Formal repeat authorization (later)

1. Keep `APPROVE_REPEATS=0` until an explicit human authorization.
2. Set `VALIDATION_GATE_REPORT` to this `aggregate_campaign_gate.json`.
3. Re-run `verify_aggregate_campaign_gate` against a clone that
   contains both experimentally validated commits; equivalence is
   re-checked from Git objects (stored `ok=true` is never enough).
4. Confirm the checkout used for a *future live* repeat matches the
   experimentally validated tip for that stratum (VM →
   `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8`; Fast → `55a10e0cddec365694a1b29a03ebe07370225184` or a newly
   validated tip). The verification-tool SHA does **not** authorize
   claiming experiments already ran on that tool commit.
5. Do not rewrite original stratum gates; do not invent missing
   runtime evidence.

