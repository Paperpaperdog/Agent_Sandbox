# benchmark/

Cross-platform Scenario A driver, workloads, verifiers and adapters.

This directory starts with **artifact acquisition and inspection** for the
pinned SWE-perf `django-11099` image. Shared driver / adapters arrive after the
trace and assertion contract are verified (see
[`../research/weeks/week-06-07/scenario_a_implementation_plan.md`](../research/weeks/week-06-07/scenario_a_implementation_plan.md)).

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
