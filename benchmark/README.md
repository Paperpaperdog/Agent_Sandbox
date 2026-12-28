# benchmark/

Cross-platform Scenario A driver, workloads, verifiers and adapters.

**Current scope (21 December 2026):** new work targets Native Pod, Agent Substrate, SIGs Agent Sandbox and OpenSandbox Batch on matched VM infrastructure. OpenSandbox Fast is paused; its adapter, frozen config and bare-metal evidence remain historical. Examples below describe existing capabilities, not authorization to run Fast or repeats. See the [current engineering roadmap](../research/weeks/week-08-10/current_engineering_roadmap.md). The historical 10/10 gate is not a v2 readiness gate; a separate four-platform protocol must be reviewed and validated.

This directory contains the shared Scenario A driver, trace-derived verifier,
resource recorder, validation/stratum gates, and adapters for all five
platforms: Native Pod, Agent Substrate, SIGs Agent Sandbox, OpenSandbox Batch,
and OpenSandbox Fast. The canonical Artifact Registry image remains IAM-blocked;
regenerated images are separately labeled and must not be described as
digest-equivalent.

## Quick start (T1)

```bash
cd ~/Agent_Sandbox
# Prefer the pinned interpreter from PYTHON_VERSION.txt (3.14):
#   uv python install 3.14
#   uv venv --python 3.14 .venv && source .venv/bin/activate
python3.14 -m pip install -r benchmark/requirements.txt
# 1) Registry auth (needs your GCP login or SA key) — see workloads/sweperf/AUTH.md
export PATH="$HOME/tools/google-cloud-sdk/bin:$PATH"
bash benchmark/workloads/sweperf/configure_registry_auth.sh --no-browser
# 2) On a Docker-capable host, inspect the pinned digest:
bash benchmark/workloads/sweperf/inspect_artifact.sh
```

`benchmark/requirements.in` lists direct dependencies; `requirements.txt` is
the exact lock for the tested Python version in `PYTHON_VERSION.txt` (3.14).
Do not run the campaign suite on a mismatched interpreter (for example system
3.13.5). Rebuild the lock only with a reviewed Python version and record the
Python executable/version in the run metadata.

## Local runtime environment file

Copy the non-secret template and fill only local/live values:

```bash
cp benchmark/configs/runtime.env.example benchmark/configs/runtime.env
chmod 600 benchmark/configs/runtime.env
```

`runtime.env` is ignored by Git. It may contain the OpenSandbox API key,
server domain, Fast template ID, kubeconfig, and preserve directory.
Orchestration controls (`GIT_SHA`, `APPROVE_REPEATS`, etc.) are forbidden in
`runtime.env` by `runtime_env.py` and must be passed in the process environment.
The runner loads it with `--env-file`:

```bash
PYTHONPATH=. python3 benchmark/run.py \
  --platform opensandbox_batch \
  --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml \
  --env-file benchmark/configs/runtime.env
```

Existing process environment variables take precedence over file values.
Never place real credentials in `runtime.env.example` or commit `runtime.env`.

The inspect script records pull/inspect/extract evidence under
`benchmark/workloads/sweperf/.cache/` and updates
`benchmark/workloads/sweperf/provenance.json`. It does **not** invent trace
commands if the image cannot be pulled.

## Offline verifier / driver tests

```bash
cd ~/Agent_Sandbox
PYTHONPATH=. python3.14 -m unittest discover -s benchmark/tests -v
```

Current pieces: `verifiers/django_11099.py`, `scenarios/scenario_a.py`,
`metrics/recorder.py`, `validation/{acceptance,gate,capacity_preflight,extract_cell_metrics}.py`,
and adapters for Native Pod, Substrate, Agent Sandbox, OpenSandbox Batch, and
OpenSandbox Fast (191/191 offline tests on CPython `3.14.11`). The shared
campaign freeze uses `configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`
(`config_sha256: 9d490e45…`, unified `+netcat-openbsd` image `12fbe34d…`, Fast
`use_server_proxy: true`). Fast bare-metal validated at `55a10e0…` (OAR
`4386453`); VM eight-cell validated at `44228aa…` (OAR `4386406`). Offline
aggregate PASS uses Natalia-approved stratum code equivalence
(`scenario_a_aggregate_campaign_gate_v1_equivalence`); exact-SHA aggregates
remain supported. `APPROVE_REPEATS` stays disabled until formal authorization.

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

OpenSandbox Batch uses the same pinned config and the OpenSandbox SDK:

```bash
export OPEN_SANDBOX_API_KEY=...
export OPEN_SANDBOX_DOMAIN=localhost:8080
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_batch \
  --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

The matrix runner accepts `ENV_FILE=benchmark/configs/runtime.env`; it loads
the file for both shell tools and `benchmark/run.py`.

OpenSandbox Fast requires a prebuilt template from the exact GHCR image and
status-API entrypoint:

```bash
export OPENSANDBOX_FAST_TEMPLATE_ID=tpl_...
PYTHONPATH=. python3 benchmark/run.py --platform opensandbox_fast \
  --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

Build that exact template before a live Fast run:

```bash
PYTHONPATH=. python3 benchmark/scripts/build_opensandbox_fast_template.py \
  --env-file benchmark/configs/runtime.env \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

The builder creates a template with the exact image, status-API entrypoint,
`SWEPERF_DISABLE_INTERNAL_SLEEP=1`, 2 CPU, 4 GiB memory and 2 GiB disk.
Save the printed `template_id` in `runtime.env` as
`OPENSANDBOX_FAST_TEMPLATE_ID`.

The Fast template is verified against the configured image, entrypoint,
`SWEPERF_DISABLE_INTERNAL_SLEEP=1`, and 2 CPU / 4 GiB / 2 GiB resource limits
before the timed sandbox acquisition. Template creation remains a separate setup
step. Fast live validation requires the bare-metal KVM/Firecracker/XFS stratum;
the frozen unified config `configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`
encodes `platform.opensandbox_fast.use_server_proxy: true` directly (so no
`OPEN_SANDBOX_USE_SERVER_PROXY` env override is required when connecting via
`port-forward` to `svc/opensandbox-server`) and pins the `+netcat-openbsd`
derivative `12fbe34d…` (`workloads/sweperf/Dockerfile.status-api-fast-nc`),
required by `fsb-sandboxtemplate-builder:release-1.2.0` (`SANDBOX_STARTUP_FAILED nc_missing`
on `6103c724…`). Do not pool bare-metal Firecracker measurements with EnOSlib VM
cells as one matched dataset.

### GHCR artifact and strict replay results

`scenario_a_ghcr_patched.yaml` preserves Natyn's original cleaned-trace image
(`bafee0…`). The published status-API derivative is pinned in
`configs/scenario_a_ghcr_status_api.yaml`:

- Image: `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`
- Trace SHA-256: `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`
- Local one-step smoke: passed with `COMPLETED`, `exit_code=0`, `completed_step=1`

The derivative adds per-job result fields to `/status`; it does not change the
trace. Both GHCR images (historical `6103c724…` and unified `+netcat-openbsd`
derivative `12fbe34d…` pinned in `configs/scenario_a_ghcr_status_api_fast_nc_v1.yaml`,
`config_sha256: 9d490e45…`) are regenerated artifacts, not equivalent to the
inaccessible canonical Artifact Registry image. OpenSandbox Fast has completed
its clean-SHA frozen bare-metal stratum gate on `55a10e0` (OAR `4386453`,
`gate_pass=true`); the unbroken 8-cell VM stratum gate on `44228aa` (OAR
`4386406`, `gate_pass=true`) plus offline equivalence-aware
`aggregate_campaign_gate_v1_equivalence` are PASS. Formal repeats
(`APPROVE_REPEATS`) remain disabled pending separate authorization.

Run all platforms from the repository root using the same pinned config:

```bash
PYTHONPATH=. python benchmark/run.py --platform native_pod --mode reference \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
PYTHONPATH=. python benchmark/run.py --platform native_pod --mode idle \
  --config benchmark/configs/scenario_a_ghcr_status_api.yaml
```

Repeat with `--platform substrate`, `--platform agent_sandbox`,
`--platform opensandbox_batch`, and `--platform opensandbox_fast`. The config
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