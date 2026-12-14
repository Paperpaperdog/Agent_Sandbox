# Live deploy 2026-12-14T125243Z — Agent Sandbox + OpenSandbox Batch (VM stratum)

- Git tip: `2b5ec12`
- OAR: `4385937` (paradoxe / EnOSlib)
- Image: `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724…`
- Trace: `67e2693…`

## Result

`CAMPAIGN_STATUS.txt`: **PASS** (retry after OpenSandbox memory relief).

| Platform | Reference | Idle |
|----------|-----------|------|
| agent_sandbox | PASS (`…T135213Z`) | PASS |
| opensandbox_batch | PASS (`…T140610Z`) | PASS |

First AS attempt (`…T132405Z`) **FAIL**ed: worker OOM scheduling (`Insufficient memory`) while OpenSandbox gateway×2 + server held 4Gi requests each. Mitigated by scaling gateway to 1 and patching gateway/server requests to 512Mi; worker image pre-pulled. Prior FAIL evidence preserved under durable preserve.

## Durable preserve (host)

`~/preserve/scenario_a_as_batch_20261214T125243Z/`

## Fixes exercised this campaign

- `create-cluster.py`: truncate `cp_node_list` / `all_node_list` (stale append → No route)
- `install-batch.sh`: callable `re.sub` for API key (digit-prefix backref bug)


## Post-campaign analysis artifacts

- `cell_metrics_20261214.json` / `cell_metrics_historical_np_substrate.json`
- `capacity_preflight_now.json`
- Research preserve mirror: `../preserve_20261214T125243Z/` (`PRESERVE_VERIFICATION.json`)
- Analysis: `../../scenario_a_as_batch_validation_analysis_2026-12-14.md`
