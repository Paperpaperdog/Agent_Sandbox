# Scenario A GHCR campaign — progress (10 December 2026)

**Branch:** `feat/scenario-a-ghcr-campaign-2026-12-10`  
**Frozen config:** `benchmark/configs/scenario_a_ghcr_status_api.yaml`  
**Image:** `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…`  
**Trace SHA-256:** `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`  
**Evidence dir:** `research/weeks/week-06-07/artifacts/scenario_a_ghcr_campaign_2026-12-10/`

## Confirmed implementation issues

1. **Status-API entrypoint bypass (P0).** Native Pod and Substrate hard-coded
   `python3 /replay.py /trace.json`, bypassing `/status_api_shim.py` and omitting
   `exit_code` / `completed_step` required by strict checking.
2. **Stale Substrate ActorTemplate.** Template refresh compared image only, so a
   prior `/replay.py` template could be reused for the new digest.
3. **Resource config mismatch.** Nested YAML `resources.{cpu,memory}` was not
   always applied; Native Pod historically read only top-level keys.
4. **`run_success` before cleanup.** Driver emitted success before reclaim; API
   transport errors during `kubectl get` were treated as “gone”.
5. **No runtime trace SHA proof.** Meta recorded the configured hash only.
6. **Matrix runner.** Defaulted toward older campaign wiring; no event-evidence
   acceptance gate; no dry-run / approve-repeats controls.

## Code changes (rationale)

| Area | Change |
| --- | --- |
| `workload_launch.py` | Shared command / CPU-memory resolution; NotFound helper; GHCR pins |
| Native Pod / Substrate / Agent Sandbox | Launch shim or image entrypoint; record effective command; reclaim NotFound-only; runtime `verify_trace_sha256` |
| Substrate template | Refresh when image **or** command differs; label worker-pod accounting boundary |
| Driver | `workload_success` then cleanup; `run_success` only after `logical_deleted`; preserve primary error if cleanup fails; runtime trace verify |
| `run.py` | `ghcr_status_api` variant; refuse historical digests / misleading provenance; propagate resources + container_command |
| Matrix + acceptance | Configurable platforms/modes; dry-run; stop-on-fail validation; PASS/FAIL/BLOCKED from events |
| Resources | Explicit counter-reset and missing-sample accounting (no zero-fill) |

## Offline tests

```text
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
→ Ran 54 tests … OK
bash -n benchmark/scripts/run_controlled_matrix.sh → OK
shellcheck → not installed on this host
```

Log: `artifacts/scenario_a_ghcr_campaign_2026-12-10/offline_unittest.log`

## Live validation

**BLOCKED** — no authorized Grid'5000 Kubernetes context on this host:

- `kubectl` missing; `/etc/kubernetes/admin.conf` absent
- `oarstat -u` shows no active job for this user
- Nodes `abacus1-{1..5}` Alive but no reservation/control-plane owned here

Do **not** start a new reservation without authorization.

### Resume commands (on authorized control plane)

```bash
cd ~/Agent_Sandbox
git checkout feat/scenario-a-ghcr-campaign-2026-12-10
export PYTHONPATH=.
export KUBECONFIG=/etc/kubernetes/admin.conf   # reservation-specific path
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
OUT_ROOT="results/scenario_a_ghcr_validation_$(date -u +%Y%m%dT%H%M%SZ)"
PRESERVE_DIR="$HOME/preserve/scenario_a_ghcr_validation"

# Preflight then sequential NP/Substrate (Agent Sandbox with Natalia):
PLATFORMS="native_pod substrate" MODES="reference idle" \
  STOP_ON_FAIL=1 PRESERVE_DIR="$PRESERVE_DIR" OUT_ROOT="$OUT_ROOT" \
  ./benchmark/scripts/run_controlled_matrix.sh validation
```

Inspect each `*.acceptance.json` before continuing. Do not set
`APPROVE_REPEATS=1` until the validation gate is PASS.

## Status matrix

| Capability | Implemented | Offline-tested | Live-validated |
| --- | --- | --- | --- |
| Status-API launch paths (NP/Substrate/AS) | yes | yes | no (BLOCKED) |
| Config / provenance / trace verify | yes | yes | no |
| Cleanup vs success + NotFound reclaim | yes | yes | no |
| Matrix runner + acceptance checker | yes | yes (incl. dry-run) | no |
| Measurement integral / reset handling | yes | yes | no |
| NP/Substrate four-cell validation | — | — | BLOCKED |
| Agent Sandbox validation | coordinate with Natalia | — | not started |
| 50-run campaign | intentionally not started | — | — |

## Distinction from historical Path C evidence

Keep `261fcc3…` / `bafee0…` results under prior artifact trees. This campaign uses
only `6103c724…` and must not be labeled canonical AR-equivalent.
