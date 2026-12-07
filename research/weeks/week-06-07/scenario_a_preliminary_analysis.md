# Scenario A preliminary analysis

**Measurement contract:** post-`9bdf956` controlled path (`a5dbbb0`…`6a9217c`)  
**Workload:** Path C regen django-11099 — **`not_digest_verified`**  
**Reservation:** OAR `4375717` (paradoxe-1, 12 h, CP `10.158.4.1`)

## Provenance

| Item | Value | Verified |
| --- | --- | --- |
| OCI tar SHA-256 | `e892fbeca11e7ce568f6627b83ba5b813100996ad0e072d911c6773b59558a65` | `sha256sum -c` **OK** |
| Registry manifest digest | `sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985` | Restored + pushed |
| Trace SHA-256 | `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68` | Recorded |
| Canonical AR pin | `sha256:7e4baaf6…` | Still **403** / not used |

## Validation matrix (1 session / combo, sequential)

Artifacts: `artifacts/sweperf-regen-20261207/results/controlled/v2/` (Native Pod) and `…/v3/` (Substrate).

| Combo | Outcome | `transport_resumed` | Notes |
| --- | --- | --- | --- |
| Native Pod reference | **PASSED** | 0 | In-sandbox Django OK; reclaim logical+physical |
| Native Pod idle | **PASSED** | 0 | 3× `post_idle_transport`; follow-up totals ~1.0–1.25 s (proxy≈0 + health≈0.51 s) |
| Substrate reference | **PASSED** | 0 | In-sandbox via runsc stdin; reclaim OK |
| Substrate idle | **PASSED** | 0 | 3× `post_idle_transport`; follow-up totals ~2.7–3.0 s |

### Contract gates (validation)

- No hidden pre-verify transport resume on native-idle path
- Follow-up latency includes proxy establishment + health
- Monotonic idle / phase durations
- Passive lifecycle observations during idle (Substrate idle: 51 lifecycle events in one gap window)
- In-sandbox `ASCIIUsernameValidator` (alice / alice+newline)
- Logical delete + physical reclaim recorded
- Unique result dirs (overwrite refused)

### Resource integrals (validation)

Initial validation idles reported `cgroup_read_failed` because the sampler used bash readonly `UID`. Fixed before the 5× pilot (`cgroup_v2_ssh` smoke now returns CPU seconds + memory bytes). Re-measure integrals from pilot sessions.

## Engineering pilot (5 sessions / combo)

**Started** on CP at 18:56 UTC under `results/controlled_pilot_5/` (no platform overlap). Sync home when complete.

## Limitations

- Regen ≠ canonical AR digest until IAM / protocol approval
- No Metrics Server; cgroup SSH is the supported meter
- Substrate `kubectl-ate top worker` still reports metrics unavailable; worker-pod cgroup used
- Idle windows in first validation were slightly longer than 243 s due to observation overhead; deadline-based sleep shipped before pilot
- Concurrency / extra platforms deferred
