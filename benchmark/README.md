# benchmark/

Cross-platform Scenario A driver, workloads, verifiers and adapters.

This directory starts with **artifact acquisition and inspection** for the
pinned SWE-perf `django-11099` image. Shared driver / adapters arrive after the
trace and assertion contract are verified (see
[`../research/weeks/week-06-07/scenario_a_implementation_plan.md`](../research/weeks/week-06-07/scenario_a_implementation_plan.md)).

## Quick start (T1)

```bash
cd ~/Agent_Sandbox
bash benchmark/workloads/sweperf/inspect_artifact.sh
```

The script records pull/inspect/extract evidence under
`benchmark/workloads/sweperf/.cache/` and updates
`benchmark/workloads/sweperf/provenance.json`. It does **not** invent trace
commands if the image cannot be pulled.
