# benchmark/

Cross-platform Scenario A driver, workloads, verifiers and adapters.

This directory contains the shared Scenario A driver, trace-derived verifier,
resource recorder, and adapters for Native Pod, Agent Substrate, and SIGs Agent
Sandbox. The canonical Artifact Registry image remains IAM-blocked; regenerated
images are separately labeled and must not be described as digest-equivalent.

## Quick start (T1)

```bash
cd ~/Agent_Sandbox
# 1) Registry auth (needs your GCP login or SA key) — see workloads/sweperf/AUTH.md
export PATH="$HOME/tools/google-cloud-sdk/bin:$PATH"
bash benchmark/workloads/sweperf/configure_registry_auth.sh --no-browser
# 2) On a Docker-capable host, inspect the pinned digest:
bash benchmark/workloads/sweperf/inspect_artifact.sh
```

The inspect script records pull/inspect/extract evidence under
`benchmark/workloads/sweperf/.cache/` and updates
`benchmark/workloads/sweperf/provenance.json`. It does **not** invent trace
commands if the image cannot be pulled.

## Offline verifier / driver tests

```bash
cd ~/Agent_Sandbox
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
```

Current pieces: `verifiers/django_11099.py`, `scenarios/scenario_a.py`,
`metrics/recorder.py`, and adapters for Native Pod, Substrate, and Agent
Sandbox. Native Pod and Substrate have recorded pilots with the historical
`261fcc3…` regenerated image. The Agent Sandbox adapter has offline tests but
still needs a live run through this shared driver.

```bash
# Live attempt only on a Ready cluster with image access:
PYTHONPATH=. python3 benchmark/run.py --platform native_pod --mode reference \
  --run-dir results/scenario_a_reference
```

Agent Sandbox can be run with the separately pinned GHCR regenerated-trace
configuration:

```bash
PYTHONPATH=. python3 benchmark/run.py --platform agent_sandbox --mode idle \
  --config benchmark/configs/scenario_a_ghcr_patched.yaml \
  --workload-variant regen
```

That command uses the original cleaned-trace image (`bafee0…`) and does not
enable strict per-job exit-status checking. For the new shared campaign, use
the status-API derivative config below; it pins one image and requires
`exit_code=0` plus expected step progress for all adapters.

### GHCR artifact and strict replay results

`scenario_a_ghcr_patched.yaml` preserves Natyn's original cleaned-trace image
(`bafee0…`). The published status-API derivative is pinned in
`configs/scenario_a_ghcr_status_api.yaml`:

- Image: `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`
- Trace SHA-256: `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`
- Local one-step smoke: passed with `COMPLETED`, `exit_code=0`, `completed_step=1`

The derivative adds per-job result fields to `/status`; it does not change the
trace. Both GHCR images are regenerated artifacts, not equivalent to the
inaccessible canonical Artifact Registry image. The full 15-step campaign and
all checkpoints on the cluster remain pending.

Run all platforms from `bingrui/` using the same pinned config:

```bash
PYTHONPATH=. python benchmark/run.py --platform native_pod --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
PYTHONPATH=. python benchmark/run.py --platform native_pod --mode idle \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

Repeat with `--platform substrate` and `--platform agent_sandbox`. The config
enables strict replay-status checking; the driver rejects unpinned images,
missing result fields, nonzero command exits, and incomplete ranges uniformly.

The event stream also retains acquire/cleanup durations, per-cycle replay
durations, and `common_first_exec_latency` (acquire completion to first replay
terminal). Idle-mode `post_idle_checkpoint_verification_latency` is the primary metric:
idle end through transport wake and cumulative verification of the previous
checkpoint. The historical `post_idle_followup_total` work-duration field is
preserved. `post_idle_to_next_replay_completion` is retained separately as the
legacy composite (idle end through that verification and the next replay).
Lifecycle observations and resource samples remain in the append-only event
stream. Keep `reference`, `idle`, and `explicit_suspend_resume` as distinct modes.