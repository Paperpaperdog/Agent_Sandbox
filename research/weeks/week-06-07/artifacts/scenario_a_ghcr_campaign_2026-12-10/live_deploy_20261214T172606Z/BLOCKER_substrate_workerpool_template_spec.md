# Blocker — Substrate WorkerPool `template.spec` rejected (freeze `55a10e0`)

**OAR:** `4386406` (Running; held pending coordination)  
**When:** 2026-12-14 platform smokes after NP+AS Guaranteed PASS  
**Frozen SHA:** `55a10e0cddec365694a1b29a03ebe07370225184`  
**Substrate pin:** `90c70ed99d806e449f2061c81c67e1be0adc6e67`

## Symptom

`SubstrateAdapter.acquire` / smoke failed:

```text
WorkerPool in version "v1" cannot be handled as a WorkerPool:
strict decoding error: unknown field "spec.template.spec"
```

## Root cause

At freeze tip, `benchmark/adapters/substrate.py` nests worker scheduling under
`spec.template.spec` (PodSpec shape) via `apply_node_selector()`.

CRD `workerpools.ate.dev` on pin `90c70ed` exposes scheduling on
`spec.template` directly (`nodeSelector`, `resources`, `tolerations`, …) —
**not** `spec.template.spec`.

Prior tip `ea1e753` applied WorkerPool **without** `template.spec` and Substrate
cells PASS’d.

## Smoke status before stop

| Platform | Smoke | Placement | QoS |
| --- | --- | --- | --- |
| Native Pod | PASS | worker `virtual-158-28-2` | Guaranteed |
| Agent Sandbox | PASS (`as-smoke` Guaranteed CR) | worker | Guaranteed |
| Agent Substrate | FAIL | — | WorkerPool apply rejected |
| OpenSandbox Batch | not reached | Batch template overlay + auth OK earlier | — |

## Why eight-cell cannot continue on this freeze

Matrix Substrate cells call the same `acquire()` path. Continuing would FAIL
Substrate under `STOP_ON_FAIL=1` without changing frozen code.

## Proposed fix (requires Natalia/Bingrui freeze bump — not applied)

Map worker pin to CRD fields:

```yaml
spec:
  template:
    resources: ...
    nodeSelector:
      kubernetes.io/hostname: <worker>
    # do NOT nest under template.spec
```

Then: bump shared Git SHA, re-run offline suite, resume eight-cell on same or
new reservation as authorized.

## Evidence preserved

- `CAMPAIGN_STATUS.substrate_smoke_fail.txt`
- `orchestrate_smokes4.nohup.out` / `platform_smokes.log`
- `substrate_smoke_diagnosis.log`
- `~/preserve/scenario_a_vm_eight_cell_20261214T172606Z/`
- Historical placement-auth / image-verify recovery notes under `live_deploy_20261214T172606Z/`

**No frozen campaign source was modified.**  
**APPROVE_REPEATS remains 0. No Fast / no repeats launched.**
