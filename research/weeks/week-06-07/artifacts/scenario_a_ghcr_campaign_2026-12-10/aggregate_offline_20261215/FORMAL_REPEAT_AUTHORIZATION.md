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

See **[`FORMAL_REPEAT_EXPERIMENTAL_PROTOCOL.md`](FORMAL_REPEAT_EXPERIMENTAL_PROTOCOL.md)**
for exact commands. Summary:

1. Keep original stratum gates immutable; pass them as `ORIGINAL_VM_GATE` /
   `ORIGINAL_BM_GATE` so equivalence binding re-checks file SHA-256s.
2. Point `VALIDATION_GATE_REPORT` at this directory’s
   `aggregate_campaign_gate.json` (schema
   `scenario_a_aggregate_campaign_gate_v1_equivalence`).
3. Use a **tools** tree with the authorization-tool fixes and an
   **`EXECUTION_REPO`** worktree whose `HEAD` is the stratum tip
   (`44228aa…` for VM, `55a10e0…` for Fast). Do not spoof `GIT_SHA`.
4. Re-run `audit_repeat_authorization_offline.py` on the execution host
   (requires CPython `3.14.11` + exact requirements lock).
5. Only after explicit human authorization set `APPROVE_REPEATS=1`.

## Fail closed

- Missing Git objects for either experimental SHA → refuse.
- Stored `equivalence.ok=true` without live Git re-verify → refuse.
- Image / config / trace / idle / stratum / cell mismatches → refuse.
- Mixing VM and bare-metal platforms in one repeat → refuse.
