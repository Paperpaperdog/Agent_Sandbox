# T1 — SWE-perf django-11099 artifact access evidence

**Date:** 6 December 2026  
**Host:** `frennes` (Grid'5000 frontend, `x86_64`)  
**Git:** includes regenerated-trace import after `df7af86`

## Goal

Verify the digest-pinned image and inspect all 15 recorded steps before writing
assertions.

Pinned reference (catalog + protocol):

```text
us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea
task: django-11099
expected_steps: 15
```

## Path taken: regenerate commands from the public trajectory

Direct Artifact Registry pull remains blocked (`IAM_PERMISSION_DENIED` /
anonymous 401). Instead, the public SWE-bench verified trajectory was
downloaded and converted with upstream `generate.py`:

| Item | Value |
| --- | --- |
| Trajectory URL | `https://swe-bench-submissions.s3.amazonaws.com/verified/20251120_livesweagent_gemini-3-pro-preview/trajs/django__django-11099/django__django-11099.traj.json` |
| Run name | `20251120_livesweagent_gemini-3-pro-preview` (SWE-perf generator default) |
| Generator | `gke-labs/sweperf` `generate-images/generate.py --local-trajs-dir ... --workers 1` |
| Workdir | `/home/bjin/sweperf-rebuild/django-11099/sweperf` |
| Output | `django__django-11099_trace.json` → repo copy `benchmark/workloads/sweperf/trace.regenerated-from-traj.json` |
| Trace SHA-256 | `d34b1d838514150b16a7c9c7997464920dad10ae7199be7b2151a63e1302ab68` |
| Entry count / type | **15** / JSON string commands |

### Cycle mapping (Scenario A protocol)

| Cycle | Steps | Role (high level) |
| --- | --- | --- |
| 1 | 1–4 | Explore layout; add `edit_file.py`; locate/read `validators.py` |
| 2 | 5–8 | Write/run reproducer; patch regex `^...$` → `\A...\Z`; re-run |
| 3 | 9–12 | Harden reproducer (Django settings / broader cases); re-run |
| 4 | 13–15 | Re-read validators; cleanup helper scripts; final git diff submit |

Full inventory: [`step_inventory.md`](../../../benchmark/workloads/sweperf/step_inventory.md) /
[`step_inventory.json`](../../../benchmark/workloads/sweperf/step_inventory.json).

## Important caveat (not a digest success)

This trace is **derived from the public trajectory**, using the same generator
family as SWE-perf. It is **not** yet proven byte-identical to `/trace.json`
inside the pinned Artifact Registry digest. Until a successful pull+extract of
that digest compares equal (or an authorized mirror of the same digest is
inspected), Scenario A evidence must label this as:

`trace_regenerated_from_public_traj_not_digest_verified`

Do **not** claim upstream image reproduction solely from this file.

## Registry auth recheck (7 Dec 2026)

Active gcloud account `suzyjin0418@gmail.com` can mint an access token, but
`GET .../manifests/sha256:7e4baaf6...` still returns **HTTP 403**
(`Permission 'artifactregistry.repositories.downloadArtifacts' denied` on
`gke-substrate-release`). Path A/B remain blocked without IAM grant or an
authorized mirror.

## Registry auth status

| Check | Result |
| --- | --- |
| User-space `gcloud` | Installed (`~/tools/google-cloud-sdk`) |
| Credentialed account with `gke-substrate-release` reader | Still missing / IAM denied on attempted paths |
| Docker on `frennes` | Absent |
| Auth playbook | [`AUTH.md`](../../../benchmark/workloads/sweperf/AUTH.md) |

## In-repo artifacts

| Path | Role |
| --- | --- |
| `benchmark/workloads/sweperf/trace.regenerated-from-traj.json` | 15 commands (committed, provenance-labeled) |
| `benchmark/workloads/sweperf/step_inventory.{md,json}` | Step/cycle inventory |
| `benchmark/workloads/sweperf/provenance.json` | Machine-readable status |
| `benchmark/workloads/sweperf/replay_api_notes.md` | Engine API from pinned `replay.py` |
| `benchmark/workloads/sweperf/inspect_artifact.sh` | Still the path for digest-verified extract when IAM+Docker exist |

## Gate status

- **Advanced:** 15 contiguous steps identified and inventoried from a public traj + official generator.
- **Still open:** digest-pinned image pull/extract, equality check vs regenerated trace, worker-runtime pull proof, T4 assertions from a live reference run.
