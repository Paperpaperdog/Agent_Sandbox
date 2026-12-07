# Regenerated SWE-perf django-11099 archive (7 Dec 2026)

**Not digest-verified** against the canonical Artifact Registry pin.

- `image/*.tar` is gitignored (large). Reload with `docker load -i image/sweperf-django-11099-regen-traj.tar`.
- SHA-256 of the tar: see `provenance/oci-tar.sha256`.
- Keep `benchmark/configs/scenario_a.yaml` (pinned) separate from `scenario_a_regen.yaml`.

## Idle pilots (OAR `4374845`)

Copied off CP under `results/`:

| Run dir | Platform | Outcome |
| --- | --- | --- |
| `results/native_pod_idle_regen/` | Native Pod | PASSED (`run_id=4c33ff8cf8de`) |
| `results/substrate_idle_regen/` | Substrate | PASSED (`run_id=f8b31c38133f`) |

Image digest used: `sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985`  
Deploy/verify logs: `cluster-logs/reservation-4374845/`.
