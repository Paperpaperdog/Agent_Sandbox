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
9. **Substrate `verify_trace_sha256` path skew (post-`bb69de0` live FAIL).**
   Confirmed in source: trace verify used `/usr/bin/runsc` with root
   `/var/lib/ate/actors/<uid>`, while workspace inspection and the in-sandbox
   django validator used Actor-bundled
   `…/sandbox-assets/gvisor/runsc` + `…/runsc-state` and InternalIP SSH.
   **Hypothesis (unresolved without primary acceptance JSON):** this skew caused
   the live Substrate reference `trace_sha256_verify_failed` / zero-verify FAIL
   on OAR `4380692`.
10. **Artifact preserve + empty `git_sha`.** Confirmed: matrix `preserve_session`
    previously swallowed copy failures (`|| true`); live CP rsync omitted `.git`,
    so `matrix_meta.json` recorded `"git_sha": ""`.
11. **`runsc exec` exit 128 with valid stdout (post-`749bbaf` smoke).** On live
    day OAR `4381822`, Actor-bundled runsc printed the correct
    `sha256sum /trace.json` then exited `128` (`waiting on pid N: sandbox is
    not running`). `_runsc_cat` already kept non-empty CONTENT; `verify_trace_sha256`
    discarded it. Fixed in `f8a3fb5` (aligned with `_runsc_cat` / django validator).

## Code changes (rationale)

| Area | Change |
| --- | --- |
| `workload_launch.py` | Shared command / CPU-memory resolution; NotFound helper; GHCR pins |
| Native Pod / Substrate / Agent Sandbox | Shim launch; runtime trace verify; reclaim NotFound-only |
| Agent Sandbox reclaim | Capture pod UID/node; passive `probe_pod_cgroup_reclaim`; Pod NotFound ≠ physical reclaim; SSH failure → unavailable |
| Native Pod reclaim | Same tri-state `probe_pod_cgroup_reclaim` (SSH failure → unknown, not success) |
| Substrate template | Refresh when image **or** command differs; worker-pod accounting boundary |
| Substrate runsc | Shared `build_runsc_resolve_bash` / `_ssh_on_node`; `verify_trace_sha256`, `_runsc_cat`, django validator, reclaim probe aligned |
| Driver | `workload_success` then cleanup; persist raw idle samples + coverage |
| Matrix + gate | Emit `validation_gate.json`; require `PRESERVE_DIR` + verified copy (fail=13); require non-empty git SHA / image digest / config hash / env; `GIT_SHA` override; full repeated campaign still needs five-platform×two-mode PASS gate |
| Acceptance | Ordering, non-empty assertions, lifecycle/resource/provenance; require usable resource values and positive idle coverage/integrals; separate workload vs measurement completeness |
| Resources | Segment on cgroup identity / resets / missing samples; report coverage; no zero-fill |

## Offline tests

Initial integration commit tests (historical): 54 OK — see `offline_unittest.log`.  
Post-`19f6045` review-fix suite: 64 OK — see `offline_unittest_review_fixes.log`.  
Post-shim follow-up: 69 OK — see `offline_unittest_followup2.log`.

Latest (diagnostic/accounting/explicit-suspend follow-up):

```text
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -q
→ Ran 88 tests … OK
bash benchmark/scripts/substrate_idle_diagnostic.sh dry-run → OK
```

Log: `artifacts/scenario_a_ghcr_campaign_2026-12-10/offline_unittest_followup_diag.log`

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

### Authorized day run — OAR `4381822` (2026-12-11) — **PASS**

| Item | Value |
| --- | --- |
| Branch tip | `f8a3fb526e1c0af7f35611ed2ad3daebea20e16f` (runsc-128 fix) |
| Day job | `4381822` `rennes-paradoxe-bjin-01` walltime 4h on `paradoxe-48` |
| Night backup | `4381790` Waiting (kept until day PASS; cancel after release) |
| CP / worker | `10.158.32.1` / `10.158.32.2` Ready |
| Substrate | lifecycle verification passed (Counter 1→2) |
| Preflight | GHCR pull both nodes; offline **79 OK**; `GIT_SHA` match |
| Smoke | `substrate_smoke_20261211T150839Z` **`ok: true`** |
| Matrix | `scenario_a_ghcr_validation_20261211T150845Z` |
| Preserve | `artifacts/…/preserve_20261211T131105Z/` (frontend NFS) |
| Evidence | `artifacts/…/live_deploy_20261211T131105Z/` |

Four cells (`STOP_ON_FAIL=1`, `REQUIRE_TRACE=1`, frozen GHCR status-API / 243s idle):

| Cell | Verdict |
| --- | --- |
| `native_pod` reference | **PASS** |
| `native_pod` idle | **PASS** |
| `substrate` reference | **PASS** |
| `substrate` idle | **PASS** |

`validation_gate.json`: `gate_pass=true`, `full_campaign_gate=false` (NP+Substrate only; not five-platform). Finished 2026-12-11T16:35:18+01:00.

Do **not** set `APPROVE_REPEATS=1` until a **five-platform** gate is PASS.

### Post-PASS scientific follow-up (2026-12-11, offline)

| Doc / tool | Content |
| --- | --- |
| [`scenario_a_substrate_idle_root_cause_2026-12-11.md`](scenario_a_substrate_idle_root_cause_2026-12-11.md) | **Confirmed:** Substrate suspend is client-explicit; no auto-suspend → 142× RUNNING is expected native-idle |
| [`scenario_a_experimental_validity_audit_2026-12-11.md`](scenario_a_experimental_validity_audit_2026-12-11.md) | Measurement biases; NP pod vs Substrate worker-pod accounting; latency naming |
| [`scenario_a_substrate_accounting_2026-12-11.md`](scenario_a_substrate_accounting_2026-12-11.md) | Worker-pod primary; optional sandbox-leaf probe; not NP-comparable |
| [`scenario_a_substrate_idle_diagnostic_plan_2026-12-11.md`](scenario_a_substrate_idle_diagnostic_plan_2026-12-11.md) | Arms A/B/C with checkpoint/cleanup/preserve; `remote-live` |
| [`scenario_a_explicit_suspend_resume_plan_2026-12-11.md`](scenario_a_explicit_suspend_resume_plan_2026-12-11.md) | Separate mechanism experiment; acceptance requires 3× suspend/resume |
| [`scenario_a_adapter_integration_guide_natalia_2026-12-11.md`](scenario_a_adapter_integration_guide_natalia_2026-12-11.md) | Interface, pin, acceptance, AS/OpenSandbox coordination |
| [`scenario_a_platform_readiness_2026-12-11.md`](scenario_a_platform_readiness_2026-12-11.md) | Five-platform matrix |
| `benchmark/scripts/substrate_idle_diagnostic.sh` | plan/dry-run/live/remote-live |
| `benchmark/scripts/run_explicit_suspend_resume.sh` | Mechanism runner (authorized cluster only) |

runsc harden: accept exit-128 **only** with well-formed `/trace.json` sha line; preserve `RUNSC_DIAG`; reject other non-zero exits even if stdout looks hashed.

### Authorized revalidation — OAR `4382249` — **FAILED** (2026-12-11)

| Item | Value |
| --- | --- |
| Tip | `29b0039` (runsc-128 fix) |
| Job | `4382249` on `paradoxe-14` (started early 19:08, walltime kill 23:08) |
| Failure | `02-prepare.sh` **CP→worker ephemeral SSH** `Permission denied` (`10.158.12.1`→`.2`) |
| Secondary | deploy wrapper `set -e` skipped `deploy.exit` → orchestrator waited until WALLTIME |
| Cells | none (no Substrate / smoke / matrix) |
| Evidence | `live_deploy_20261211T161019Z/` |

**Regression fixes (pre-retry):** `02-prepare.sh` now mints a fresh key, installs pubkey with retries, and uses explicit `-i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes` for CP→worker; `run_deploy_capture_exit.sh` always records `deploy.exit`; unit tests in `benchmark/tests/test_enoslib_prepare.py` (8 OK; full suite **96 OK**).

### Authorized retry — OAR `4385057` (2026-12-13) — **PASS**

| Item | Value |
| --- | --- |
| Job | `4385057` on `paradoxe-27` (`rennes-paradoxe-bjin-00`, 4h) |
| Window | 2026-12-13 16:13:16 → 17:33:26 (released after preserve) |
| CP / worker | `10.158.8.1` / `10.158.8.2` (`virtual-158-8-*`) Ready |
| Tip at run | `29b0039` + working-tree prepare/capture/`ssh -n`/KUBECONFIG-test fixes (rsync’d) |
| Substrate | pin `90c70ed…`; lifecycle verification passed (Counter 1→2) |
| Preflight | GHCR pull both nodes; cgroup v2; offline suite OK after AS KUBECONFIG isolation fix |
| Smoke | `ok: true` (health, runtime trace SHA-256, first replay segment, lifecycle, cleanup) |
| Matrix | `scenario_a_ghcr_validation_20261213T160651Z` |
| Preserve | `preserve_20261213T144052Z/` (frontend NFS; per-cell + smoke) |
| Evidence | `live_deploy_20261213T144052Z/` (`CAMPAIGN_STATUS=PASS`) |

Four cells (`STOP_ON_FAIL=1`, `REQUIRE_TRACE=1`, frozen GHCR status-API):

| Cell | Verdict |
| --- | --- |
| `native_pod` reference | **PASS** (`run_rc=0` `accept_rc=0`) |
| `native_pod` idle | **PASS** |
| `substrate` reference | **PASS** |
| `substrate` idle | **PASS** |

`validation_gate.json`: `gate_pass=true`, `full_campaign_gate=false` (NP+Substrate only).  
`MATRIX_EXIT=0`. Finished 2026-12-13T17:33:24+01:00. Reservation released after durable preserve verified.

**Ops notes from this run (fixed before/during resume):**
1. CP→worker SSH now uses explicit `-i` + `IdentitiesOnly` (regressed on `4382249`).
2. `run_deploy_capture_exit.sh` always writes `deploy.exit`.
3. Substrate poll must not self-match `pgrep -f deploy-all` (use `[d]eploy/...` / log-pass break).
4. Preflight remote `ssh` inside a stdin-fed script needs `ssh -n`.
5. AS unit test must isolate ambient `KUBECONFIG` during live preflight.

Do **not** set `APPROVE_REPEATS=1` until a **five-platform** gate is PASS.

### Authorized AS + Batch — OAR `4385937` (2026-12-14) — **PASS** (retry)

| Item | Value |
| --- | --- |
| Tip at run | `2b5ec12` |
| Job | `4385937` on `paradoxe-37` (8h walltime) |
| CP / worker | `10.158.28.1` / `10.158.28.2` Ready |
| First AS reference | **FAIL** Pending / `Insufficient memory` (OS gateway×2+server @4Gi) |
| Relief | gateway×1, gateway/server requests 512Mi, worker image pre-pull |
| Matrix AS | `…T135213Z` reference+idle **PASS** |
| Matrix Batch | `…T140610Z` reference+idle **PASS** |
| Preserve | `~/preserve/scenario_a_as_batch_20261214T125243Z/` + `preserve_20261214T125243Z/` |
| Analysis | [`scenario_a_as_batch_validation_analysis_2026-12-14.md`](scenario_a_as_batch_validation_analysis_2026-12-14.md) |

Do **not** set `APPROVE_REPEATS=1`. Eight-cell VM stratum matrix still needs
explicit authorization on a clean tip that includes capacity-relief install defaults.

### Authorized VM eight-cell — OAR `4385937` tip `ea1e753` — **PASS_WITH_BATCH_RETRY**

| Item | Value |
| --- | --- |
| Tip | `ea1e753` |
| Substrate | pin `90c70ed…`; Counter lifecycle passed |
| Eight-cell `…T150902Z` | NP/Sub/AS ×2 **PASS**; Batch ref **FAIL** (`MISSING_API_KEY`) |
| Batch retry `…T162349Z` | ref+idle **PASS** after restoring API key into `runtime.env` |
| Preserve | `~/preserve/scenario_a_vm_eight_cell_20261214T154720Z/` |
| Analysis | [`scenario_a_vm_eight_cell_analysis_2026-12-14.md`](scenario_a_vm_eight_cell_analysis_2026-12-14.md) |

`vm_stratum_gate` for the single eight-cell stamp is false; combined platform
coverage on this tip is 8/8 PASS across two stamps. Do **not** set
`APPROVE_REPEATS=1`.

## Status matrix

| Capability | Implemented | Offline-tested | Live-validated |
| --- | --- | --- | --- |
| Status-API launch paths (NP/Substrate/AS/Batch) | yes | yes | NP+Substrate PASS on `4381822`/`4385057`; AS+Batch PASS on `4385937` |
| Config / provenance / trace verify | yes | yes | live PASS (incl. Substrate runtime trace; AS/Batch Dec 14) |
| Shared Substrate runsc/SSH helper + exit-128 CONTENT keep | yes | yes | live smoke+matrix PASS |
| Hard-fail artifact preserve | yes | yes | live NFS preserve after smoke + each cell |
| Cleanup vs success + cgroup reclaim (incl. AS/Batch) | yes | yes | NP+Substrate+AS+Batch reclaim fields in cell dirs |
| Matrix runner + acceptance + repeat gate | yes | yes | 2×2 gates PASS; eight-cell VM + five-platform still open |
| Raw idle samples + identity-safe integrals | yes | yes | idle cells PASS with preserved run dirs |
| NP/Substrate four-cell validation | yes | yes | **PASS** (all four) on `4385057` |
| EnOSlib prepare CP→worker SSH + deploy.exit capture | yes | yes (`test_enoslib_prepare`) | live PASS on `4385057` / `4385937` |
| Agent Sandbox validation | yes | yes | **PASS** ref+idle on `4385937` (after OS mem relief) |
| OpenSandbox Batch validation | yes | yes (+ capacity relief) | **PASS** ref+idle on `4385937` |
| OpenSandbox control-plane capacity preflight | yes | yes (`test_cluster_capacity_preflight`) | required when OS co-located with 4Gi workloads |
| 50-run campaign | intentionally not started | — | — |

## Distinction from historical Path C evidence

Keep `261fcc3…` / `bafee0…` results under prior artifact trees. This campaign uses
only `6103c724…` and must not be labeled canonical AR-equivalent.
