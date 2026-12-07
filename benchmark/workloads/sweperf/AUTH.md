# SWE-perf image registry authentication

Pinned Scenario A image:

```text
us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea
```

## Why anonymous pull fails

`frennes` probes return **HTTP 401** from Artifact Registry. The repository
`gke-substrate-release/benchmark` is **not public**. Upstream SWE-perf documents
that consumers should authenticate to GCP and preferably **copy** the official
images into a registry they control (`./sweperf copy-images ...`).

## Prerequisites on the pull host

1. Docker (or compatible) for `inspect_artifact.sh`
2. Google Cloud SDK (`gcloud`)
3. An identity that can **read** the source repository **or** a private mirror
   that already holds the same digest

`frennes` does not ship Docker. Prefer a reserved Grid'5000 node/VM, or an
authorized workstation, for the actual pull.

## Path A — Direct pull (if you have IAM on `gke-substrate-release`)

```bash
# Optional: use the user-space SDK if installed under ~/tools
export PATH="$HOME/tools/google-cloud-sdk/bin:$PATH"

cd ~/Agent_Sandbox
# Interactive (browser) or headless:
bash benchmark/workloads/sweperf/configure_registry_auth.sh
# bash benchmark/workloads/sweperf/configure_registry_auth.sh --no-browser

# Or service account (place key outside git; never commit it):
# export GOOGLE_APPLICATION_CREDENTIALS=/secure/path/sa.json
# bash benchmark/workloads/sweperf/configure_registry_auth.sh

bash benchmark/workloads/sweperf/inspect_artifact.sh
python3 benchmark/workloads/sweperf/analyze_trace.py
```

Required role on the source repo: `roles/artifactregistry.reader`.

## Path B — Official copy into your GCP project (recommended by SWE-perf)

If you cannot get IAM on `gke-substrate-release`, but you **can** authenticate as
a GCP user that is allowed to read the official suite (as assumed by
`./sweperf copy-images`):

```bash
gcloud auth login
gcloud auth configure-docker us-central1-docker.pkg.dev us-docker.pkg.dev
git clone https://github.com/gke-labs/sweperf.git
cd sweperf
git checkout c30c0d6d347d5715a48c543992f90363659fc6ef
./sweperf copy-images us-central1-docker.pkg.dev/<YOUR_PROJECT>/<YOUR_REPO>
```

Then point inspection at the **same digest** in your mirror:

```bash
export IMAGE_REF='us-central1-docker.pkg.dev/<YOUR_PROJECT>/<YOUR_REPO>/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea'
bash ~/Agent_Sandbox/benchmark/workloads/sweperf/inspect_artifact.sh
```

Record the mirror URL in `provenance.json` / the T1 evidence note. Do not
replace the digest.

## Path C — Rebuild from source (exploration only; breaks digest pin)

`gke-labs/sweperf` `generate-images/generate.py` can rebuild trajectories into
local images. A rebuilt image will have a **new digest** and is **not** the
pinned Scenario A artifact unless independently proven bit-identical. Use only
to unblock local understanding; keep Scenario A evidence on Path A/B.

## Secrets hygiene

- Never commit service-account JSON, ADC files, or `~/.docker/config.json`
- Store keys outside the repo (e.g. `~/secrets/`) with mode `600`
- `benchmark/workloads/sweperf/.cache/` is gitignored

## What this repository cannot do for you

No script in this repo can create IAM on Google's `gke-substrate-release`
project. Someone with access must grant your user/SA, or you must use a
permitted copy workflow into a project you own.

Concrete ask + troubleshooter URL for the current Grid'5000 account:
[`research/weeks/week-06-07/ar_access_request.md`](../../../research/weeks/week-06-07/ar_access_request.md).
