# T1 — SWE-perf django-11099 artifact access evidence

**Date:** 6 December 2026  
**Host:** `frennes` (Grid'5000 frontend, `x86_64`)  
**Git:** post-`ce37b64` working tree with `benchmark/` scaffolding

## Goal

Verify the digest-pinned image and inspect all 15 recorded steps before writing
assertions.

Pinned reference (catalog + protocol):

```text
us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea
task: django-11099
expected_steps: 15
```

Catalog confirmation (upstream commit `7319f1a`):
[`sweperf-images.json`](https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/sweperf-images.json)
lists `django-11099` with this digest and `"steps": 15`.

## What was created in-repo

| Path | Role |
| --- | --- |
| [`benchmark/README.md`](../../../benchmark/README.md) | Module entry |
| [`benchmark/configs/scenario_a.yaml`](../../../benchmark/configs/scenario_a.yaml) | Pinned digest / ranges / idle |
| [`benchmark/workloads/sweperf/inspect_artifact.sh`](../../../benchmark/workloads/sweperf/inspect_artifact.sh) | Pull → inspect → extract `/trace.json` |
| [`benchmark/workloads/sweperf/analyze_trace.py`](../../../benchmark/workloads/sweperf/analyze_trace.py) | Build 15-step inventory once trace exists |
| [`benchmark/workloads/sweperf/client.py`](../../../benchmark/workloads/sweperf/client.py) | Minimal `/execute` + `/status` helpers |
| [`benchmark/workloads/sweperf/replay_api_notes.md`](../../../benchmark/workloads/sweperf/replay_api_notes.md) | Engine semantics from pinned `replay.py` |
| [`benchmark/workloads/sweperf/provenance.json`](../../../benchmark/workloads/sweperf/provenance.json) | Machine-readable access status |

`trace.json` is gitignored until redistribution/licensing is reviewed.

## Actual access attempts on `frennes`

| Check | Result |
| --- | --- |
| `docker` / `podman` / `nerdctl` | **Not installed** |
| Anonymous manifest GET to Artifact Registry | **HTTP 401** `UNAUTHORIZED` / no anonymous token |
| Upstream catalog metadata | **OK** — digest and step count confirmed |
| Upstream `replay.py` API read | **OK** — notes recorded; no invented django commands |

`bash benchmark/workloads/sweperf/inspect_artifact.sh` therefore exits with
`blocked_no_docker` and refreshes `provenance.json`.

## Actionable blocker (not a success claim)

To close the T1 gate (exact digest contents + 15-step inventory):

1. Use a **Docker-capable** host (Grid'5000 node/VM with Docker or containerd+nerdctl, or an authorized workstation).
2. Authenticate to `us-docker.pkg.dev` (typically `gcloud auth configure-docker` / service account with `Artifact Registry Reader`), **or** obtain an authorized mirror/cache of the same digest.
3. Re-run:

```bash
cd ~/Agent_Sandbox
bash benchmark/workloads/sweperf/inspect_artifact.sh
python3 benchmark/workloads/sweperf/analyze_trace.py
```

4. Separately verify the same digest can be pulled on the **Grid'5000 worker runtime** that will run Native Pod / Substrate pilots (frontend success alone is insufficient).

## What is explicitly not claimed

- The 15 concrete django commands are **not** listed here (image contents not extracted).
- No assertion contract derived yet (blocked on trace).
- No worker-runtime pull proof yet.
- Replay API notes describe the engine only.

## Credential follow-up (6 December 2026, later same day)

| Item | Status |
| --- | --- |
| User-space `gcloud` (`~/tools/google-cloud-sdk`, v594.0.1) | Installed on `frennes` |
| Credentialed GCP account | **None** (`gcloud auth list` empty) |
| Docker on `frennes` | Still absent (`docker.io` available via apt, needs root/node) |
| Auth helper | [`configure_registry_auth.sh`](../../../benchmark/workloads/sweperf/configure_registry_auth.sh) + [`AUTH.md`](../../../benchmark/workloads/sweperf/AUTH.md) |

**Still required from a human with GCP access:** complete `gcloud auth login` (or provide a reader SA key outside git), then either pull `gke-substrate-release` directly or `sweperf copy-images` into an owned project. No repository script can grant IAM on Google's project.

## Gate status

- **Partial:** scaffolding + catalog/API provenance + reproducible blocker documented; `gcloud` ready for login.
- **Open:** GCP identity with registry read, Docker-capable pull host, `/trace.json` extraction, 15-step inventory, worker pull check.
