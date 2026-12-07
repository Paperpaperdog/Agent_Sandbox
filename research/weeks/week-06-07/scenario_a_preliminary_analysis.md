# Scenario A preliminary analysis (draft)

**Status:** P0 measurement contract landed (`a5dbbb0`+); controlled validation runs pending new Grid'5000 reservation (OAR wait).  
**Workload:** Path C regen django-11099 — **`not_digest_verified`**. Canonical AR digest still IAM-blocked.

## Provenance check

| Item | Value | Verified |
| --- | --- | --- |
| OCI tar SHA-256 | `e892fbeca11e7ce568f6627b83ba5b813100996ad0e072d911c6773b59558a65` | `sha256sum -c` **OK** (7 Dec 2026) |
| Local registry manifest digest | `sha256:261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985` | Matches config + MANIFEST |
| Trace SHA-256 | `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68` | Recorded |
| Canonical AR pin | `sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea` | **Not accessible** (403) |

## Feasibility baseline (pre-contract; OAR `4374845`)

These runs **passed functionally** but used the old contract (hidden `transport_resumed` before post-idle verify; Metrics API / `top actor` broken). Treat as feasibility only.

| Combo | Outcome | Notes |
| --- | --- | --- |
| Native Pod reference | PASSED (earlier reservation) | `native_pod_reference_regen2` |
| Native Pod idle | PASSED | `4c33ff8cf8de`; 3×~243.003 s; 3× `transport_resumed` (warm path) |
| Substrate reference | PASSED (earlier) | `substrate_reference_regen3` |
| Substrate idle | PASSED | `f8b31c38133f`; 3×~243.00 s; same warm-path limitation |

Raw events: `artifacts/sweperf-regen-20261207/results/`.

## P0 contract corrections (for controlled runs)

1. Native-idle no longer resumes transport before first post-idle interaction; follow-up latency includes proxy+health.
2. Idle `measured_seconds` uses monotonic clock; passive lifecycle + cgroup integrals during idle.
3. Resource path: node cgroup v2 (CPU-seconds, GiB-seconds); Metrics API absence recorded explicitly.
4. In-sandbox Django `ASCIIUsernameValidator` checks; missing vs transport failure classes.
5. Logical delete + physical reclaim checks; unique result dirs; failures preserved.

## Controlled matrix (pending)

Reservation OAR `4375717` (12 h, paradoxe) scheduled ~18:27 CET 7 Dec 2026. Plan:

1. One validation session per combo (sequential, no overlap)
2. After gates: five independent sessions per combo
3. Fill success rates, follow-up latency components, idle resource integrals, lifecycle traces below

### Results placeholders

| Combo | validation | pilot success | follow-up p50 | idle CPU-s | idle GiB-s | reclaim OK |
| --- | --- | --- | --- | --- | --- | --- |
| NP reference | TBD | TBD | — | — | — | TBD |
| NP idle | TBD | TBD | TBD | TBD | TBD | TBD |
| Sub reference | TBD | TBD | — | — | — | TBD |
| Sub idle | TBD | TBD | TBD | TBD | TBD | TBD |

## Limitations

- Regen ≠ canonical digest until IAM / protocol change approved.
- No Metrics Server on EnOSlib cluster; cgroup SSH sampling is the supported path.
- Substrate `kubectl-ate top worker` reports `metrics unavailable` without Metrics API; cgroup on worker pod used instead.
- Concurrency / additional platforms deferred until two-platform contract validates.
