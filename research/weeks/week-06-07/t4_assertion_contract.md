# T4 — Cumulative assertion contract (draft + unit-tested logic)

**Date:** 6 December 2026  
**Trace:** `benchmark/workloads/sweperf/trace.regenerated-from-traj.json`  
**Trace SHA-256:** `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68`

## What is ready

| Artifact | Role |
| --- | --- |
| [`assertion_manifest.yaml`](../../../benchmark/verifiers/assertion_manifest.yaml) | Checkpoint → assertion map justified by real steps |
| [`django_11099.py`](../../../benchmark/verifiers/django_11099.py) | Executable cumulative checks (files + replay progress) |
| [`scenario_a.py`](../../../benchmark/scenarios/scenario_a.py) | Driver: reference (0 idle) vs main (3×243 s) schedules |
| Unit tests | Verifier positive/negative + orchestration (4 vs 7 verifies; no polls in idle) |

### Checkpoint summary

| Checkpoint | After steps | Key expected state |
| --- | --- | --- |
| V1 | 1–4 | `edit_file.py` present; `reproduce_issue.py` absent; validators still old `^...$` regex (pending live confirm); `last_completed_step=4` |
| V1–2 | 5–8 | helpers present; validators contain `\A...\Z` and not `^...$`; step=8 |
| V1–3 | 9–12 | same patched validators + helpers; step=12 |
| V1–4 | 13–15 | helpers **removed**; patched validators remain; step=15 |

Failure classes distinguished: `application_state_loss` vs `replay_server_state_loss`.

## Explicit gaps (not silently passed)

- Functional Django validator behavior check (`A_gap_functional_validator_behavior`) deferred until a live testbed run with non-mutating controls.
- C1 “unpatched regex” expectation must be confirmed against the **actual** image/workspace bytes; if the baked image differs, freeze observed C1 content instead of the traj-derived old string.
- No live continuous reference logs yet (needs Docker/Pod + image or rebuilt container).

## Offline tests run

```bash
cd ~/Agent_Sandbox
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
```

## Gate status

- **Partial:** contract drafted from real commands; verifier/driver logic unit-tested.
- **Open:** four-boundary live reference logs; freeze measured expected values; positive/negative controls on a real workspace; digest equality vs regenerated trace.
