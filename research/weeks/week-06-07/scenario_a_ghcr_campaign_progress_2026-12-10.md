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

**BLOCKED (2026-12-10)** — tip `11dc296`; no authorized OAR job for `bjin`.

Preflight on `frennes`:

| Check | Result |
| --- | --- |
| Branch tip | `11dc296072cd89943d9dc5d90f4dabd1df78f779` |
| Offline tests | **69 OK** (re-run before live attempt) |
| `oarstat -u bjin` | empty |
| Leftover CP `10.158.4.1` | unreachable (prior EnOSlib cluster expired) |
| QCOW2 image | present at `~/images/debian13-k8s-large.qcow2` |
| Live NP/Substrate cells | **not started** (no fabricated results) |

Exact reservation → deploy → preflight → four-cell commands:
[`artifacts/scenario_a_ghcr_campaign_2026-12-10/live_validation_blocked_2026-12-10.md`](artifacts/scenario_a_ghcr_campaign_2026-12-10/live_validation_blocked_2026-12-10.md)

No new OAR reservation was created from this session. After you authorize
EnOSlib `01-deploy.sh` (or hand an existing Ready CP), run the four cells
sequentially with `STOP_ON_FAIL=1`, preserve artifacts off the VM, then update
this report with actual PASS/FAIL/BLOCKED paths.

Do **not** set `APPROVE_REPEATS=1` until a **five-platform** gate is PASS.

## Status matrix

| Capability | Implemented | Offline-tested | Live-validated |
| --- | --- | --- | --- |
| Status-API launch paths (NP/Substrate/AS) | yes | yes | no (BLOCKED) |
| Config / provenance / trace verify | yes | yes | no |
| Cleanup vs success + cgroup reclaim (incl. AS) | yes | yes | no |
| Matrix runner + acceptance + repeat gate | yes | yes | no |
| Raw idle samples + identity-safe integrals | yes | yes | no |
| NP/Substrate four-cell validation | — | — | BLOCKED |
| Agent Sandbox validation | coordinate with Natalia | — | not started |
| 50-run campaign | intentionally not started | — | — |

## Distinction from historical Path C evidence

Keep `261fcc3…` / `bafee0…` results under prior artifact trees. This campaign uses
only `6103c724…` and must not be labeled canonical AR-equivalent.
