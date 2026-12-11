# Scenario A GHCR campaign — progress (10 December 2026)

**Branch:** `feat/scenario-a-ghcr-campaign-2026-12-10`  
**Frozen config:** `benchmark/configs/scenario_a_ghcr_status_api.yaml`  
**Image:** `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…`  
**Trace SHA-256:** `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`  
**Evidence dir:** `research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/`

## Confirmed implementation issues

1. **Status-API entrypoint bypass (P0).** Native Pod and Substrate hard-coded
   `python3 /replay.py /trace.json`, bypassing `/status_api_shim.py`.
2. **Stale Substrate ActorTemplate.** Image-only refresh could reuse `/replay.py`.
3. **Resource config mismatch.** Nested YAML `resources.{cpu,memory}` not always applied.
4. **`run_success` before cleanup.** Transport errors treated as “gone”.
5. **No runtime trace SHA proof.** Meta recorded the configured hash only.
6. **Matrix runner.** Weak defaults; no event-evidence acceptance gate.
7. **Review follow-up (post-`7be88ed`).** Agent Sandbox equated Pod NotFound with
   physical reclaim (`physically_reclaimed=None` always); `APPROVE_REPEATS=1` did
   not verify a matching ten-cell PASS gate; acceptance could PASS without
   assertion/lifecycle/resource/provenance evidence; idle integrals could bridge
   incompatible cgroup identities and missing-data gaps.
8. **Second review follow-up (post-`19f6045`).** Native Pod still used boolean
   `cgroup_path_exists` (SSH failure looked like reclaim success); partial
   platform gates could authorize full repeated campaigns; acceptance treated
   empty/zero coverage fields as sufficient measurement evidence.

## Code changes (rationale)

| Area | Change |
| --- | --- |
| `workload_launch.py` | Shared command / CPU-memory resolution; NotFound helper; GHCR pins |
| Native Pod / Substrate / Agent Sandbox | Shim launch; runtime trace verify; reclaim NotFound-only |
| Agent Sandbox reclaim | Capture pod UID/node; passive `probe_pod_cgroup_reclaim`; Pod NotFound ≠ physical reclaim; SSH failure → unavailable |
| Native Pod reclaim | Same tri-state `probe_pod_cgroup_reclaim` (SSH failure → unknown, not success) |
| Substrate template | Refresh when image **or** command differs; worker-pod accounting boundary |
| Driver | `workload_success` then cleanup; persist raw idle samples + coverage |
| Matrix + gate | Emit `validation_gate.json`; full repeated campaign requires five-platform×two-mode PASS gate; partial validation remains allowed but cannot authorize full repeats; refuse `validation` with `REPEATS>1` |
| Acceptance | Ordering, non-empty assertions, lifecycle/resource/provenance; require usable resource values and positive idle coverage/integrals; separate workload vs measurement completeness |
| Resources | Segment on cgroup identity / resets / missing samples; report coverage; no zero-fill |

## Offline tests

Initial integration commit tests (historical): 54 OK — see `offline_unittest.log`.  
Post-`19f6045` review-fix suite: 64 OK — see `offline_unittest_review_fixes.log`.

Latest focused follow-up:

```text
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
→ Ran 69 tests … OK
bash -n benchmark/scripts/run_controlled_matrix.sh → OK
shellcheck → not installed on this host
```

Log: `artifacts/scenario_a_ghcr_campaign_2026-12-10/offline_unittest_followup2.log`

## Live validation

### Earlier BLOCKED note (superseded)

[`artifacts/scenario_a_ghcr_campaign_2026-12-10/live_validation_blocked_2026-12-10.md`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_validation_blocked_2026-12-10.md)
recorded tip `11dc296` with **no** OAR job. That gate was later cleared by an
authorized EnOSlib reservation.

### Authorized run — OAR `4380692` (2026-12-10 → 2026-12-11)

| Item | Value |
| --- | --- |
| Branch tip at deploy | `5ae72d2e479413ba35f7c039d051dcdf39cf77ed` |
| Job | `4380692` `rennes-paradoxe-bjin-00` |
| Undercloud | `paradoxe-27.rennes.grid5000.fr` |
| Start / stop | 2026-12-10 15:46:57 → 2026-12-11 03:47:32 (**WALLTIME**) |
| CP / worker | `10.158.32.1` / `10.158.32.2` (both Ready) |
| Substrate pin | `90c70ed99d806e449f2061c81c67e1be0adc6e67` |
| Counter verify | **passed** (1→2); actor left suspended |
| Offline on CP | **69 OK** |
| GHCR `6103c724…` | pulled on CP and worker via `ctr` |
| Evidence tree | `artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261210T134702Z/` |

### Four-cell matrix (`STOP_ON_FAIL=1`)

Campaign id: `scenario_a_ghcr_validation_20261210T151940Z`

Observed from frontend poll of CP console / `validation_gate.json` fragments
([`four_cell_poll.log`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261210T134702Z/four_cell_poll.log),
[`four_cell_status_reconstructed.json`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_deploy_20261210T134702Z/four_cell_status_reconstructed.json)):

| Cell | Result | Notes |
| --- | --- | --- |
| `native_pod` reference | **PASS** | `run_rc=0` `accept_rc=0` at 15:20:24Z |
| `native_pod` idle | **PASS** (inferred) | started 15:20:24Z; gate later shows PASS=2 before FAIL |
| `substrate` reference | **FAIL** (inferred) | gate checks: `verify_count_reference_expected_4_got_0`, empty `completed_steps`, `trace_sha256_verify_failed`, missing lifecycle/resource samples; `exit_code=1` |
| `substrate` idle | **not run** | `STOP_ON_FAIL=1` |

Gate summary captured on CP: `verdict_counts={PASS:2, FAIL:1, BLOCKED:0}`,
`gate_pass=false`. First gate write visible in poll ~15:34:05Z.

### Evidence gap (important)

Full per-cell run dirs / `.acceptance.json` / matrix console lived on the CP VM
only. Frontend rsync of those artifacts **did not complete** before OAR walltime
destroyed the reservation. Do **not** treat poll-log reconstruction as a
substitute for primary acceptance JSON. A follow-up reservation is required to
re-run Substrate cells with early off-node preserve after each cell.

Do **not** set `APPROVE_REPEATS=1` until a **five-platform** gate is PASS.

## Status matrix

| Capability | Implemented | Offline-tested | Live-validated |
| --- | --- | --- | --- |
| Status-API launch paths (NP/Substrate/AS) | yes | yes | partial (NP PASS; Substrate FAIL) |
| Config / provenance / trace verify | yes | yes | NP path exercised; Substrate FAIL included trace verify issue |
| Cleanup vs success + cgroup reclaim (incl. AS) | yes | yes | NP reclaim fields seen in gate fragment; AS not live |
| Matrix runner + acceptance + repeat gate | yes | yes | live gate emitted; `gate_pass=false` |
| Raw idle samples + identity-safe integrals | yes | yes | NP idle inferred PASS; raw samples not preserved off-node |
| NP/Substrate four-cell validation | — | — | **stopped on Substrate reference FAIL**; idle Substrate not run |
| Agent Sandbox validation | coordinate with Natalia | — | not started |
| 50-run campaign | intentionally not started | — | — |

## Distinction from historical Path C evidence

Keep `261fcc3…` / `bafee0…` results under prior artifact trees. This campaign uses
only `6103c724…` and must not be labeled canonical AR-equivalent.
