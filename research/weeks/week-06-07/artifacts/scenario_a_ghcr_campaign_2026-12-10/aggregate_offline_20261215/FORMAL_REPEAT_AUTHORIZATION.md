# Formal repeat authorization (post-aggregate PASS)

**Status:** Aggregate campaign gate is **PASS** under
`scenario_a_aggregate_campaign_gate_v1_equivalence`.  
**`APPROVE_REPEATS` remains `0` / false** until a separate human authorization.

## What already happened

| Item | Value |
| --- | --- |
| Fast experimental tip | `55a10e0cddec365694a1b29a03ebe07370225184` |
| VM experimental tip | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` |
| Aggregate artifact | `aggregate_campaign_gate.json` in this directory |
| Equivalence certificate | `stratum_code_equivalence.json` (re-verified from Git objects) |

Experiments ran on the experimentally validated SHAs above. The
**verification-tool Git SHA** recorded in the aggregate identifies only the
offline commit that built/verified these artifacts. Do **not** claim that
live cells executed on the verification-tool commit.

## How to authorize repeats later (without another validation cycle)

1. Keep original stratum gates immutable (`bare_metal_stratum_gate.json`,
   `vm_stratum_gate.json` and the `.original.json` copies here).
2. Point `VALIDATION_GATE_REPORT` at this directory’s
   `aggregate_campaign_gate.json`.
3. On the machine that will run repeats, ensure the Git object store contains
   both experimentally validated commits, then re-run:

   ```bash
   PYTHONPATH=. python3 - <<'PY'
   from pathlib import Path
   from benchmark.validation.gate import verify_aggregate_campaign_gate
   gate = Path("research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/aggregate_offline_20261215/aggregate_campaign_gate.json")
   r = verify_aggregate_campaign_gate(
       gate,
       git_sha="44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8",
       image="ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52",
       config_digest="9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6",
       trace_sha256="67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a",
       idle_duration_s=243,
       repo=Path("."),
       repeat_stratum="vm",  # or "bare_metal"
   )
   print(r.ok, r.reasons)
   PY
   ```

4. Checkout / record the **execution source** for the stratum being repeated:
   - VM repeats → tree at experimentally validated VM SHA `44228aa…`
     (or a newly validated tip with a fresh VM stratum gate).
   - Fast repeats → tree at experimentally validated Fast SHA `55a10e0…`
     (or a newly validated tip with a fresh bare-metal gate).
5. Record the actual `git rev-parse HEAD` of the execution checkout in the
   repeat’s `matrix_meta.json`. That is how future audits verify execution
   source **without** forcing a full re-validation cycle solely because the
   offline verification-tool commit advanced.
6. Only after explicit authorization set `APPROVE_REPEATS=1` for that matrix
   invocation. Default remains `0`.

## Fail closed

- Missing Git objects for either experimental SHA → refuse.
- Stored `equivalence.ok=true` without live Git re-verify → refuse.
- Image / config / trace / idle / stratum / cell mismatches → refuse.
- Mixing VM and bare-metal platforms in one repeat → refuse.
