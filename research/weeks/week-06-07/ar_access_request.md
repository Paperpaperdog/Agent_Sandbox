# Artifact Registry access request (pinned SWE-perf image)

**Date:** 7 December 2026  
**Requester GCP account:** `suzyjin0418@gmail.com`  
**Goal:** read the Scenario A pinned digest so Path A/B evidence can replace the Path C regen image.

## Resource

```text
projects/gke-substrate-release/locations/us/repositories/benchmark
image: us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf
digest: sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea
```

## Observed failure

Authenticated `gcloud` token still gets:

- HTTP **403** on manifest GET
- `artifactregistry.repositories.downloadArtifacts` denied
- `artifactregistry.repositories.get` denied (cannot even describe the repo)
- no `getIamPolicy` on project `gke-substrate-release`

Troubleshooter (from gcloud):  
https://console.cloud.google.com/iam-admin/troubleshooter/summary;errorId=CiQwMWEyNTAxZC04NGJhLTc3ZTgtODYxMi1hZTczNjkwNTY3NDYSQnByb2plY3RzL2drZS1zdWJzdHJhdGUtcmVsZWFzZS9sb2NhdGlvbnMvdXMvcmVwb3NpdG9yaWVzL2JlbmNobWFyaw%3D%3D

## Ask (copy/paste for Substrate / SWE-perf maintainers)

Please grant `suzyjin0418@gmail.com` **Artifact Registry Reader** on repository
`gke-substrate-release` / `us` / `benchmark` (role
`roles/artifactregistry.reader`), **or** provide an authorized mirror of the
same digest we can pull.

Minimal verify after grant:

```bash
export PATH="$HOME/tools/google-cloud-sdk/bin:$PATH"
gcloud auth login   # if needed
TOKEN=$(gcloud auth print-access-token)
curl -sS -o /dev/null -w '%{http_code}\n' \
  -H "Authorization: Bearer $TOKEN" \
  "https://us-docker.pkg.dev/v2/gke-substrate-release/benchmark/sweperf/manifests/sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea"
# expect 200
```

Then on a Docker host: `bash benchmark/workloads/sweperf/configure_registry_auth.sh` and
`bash benchmark/workloads/sweperf/inspect_artifact.sh`.

## What we already have without AR

Path C regen four-cycles (Native Pod + Substrate suspend/resume) are recorded
under this week folder, labeled **`not_digest_verified`**. They do **not**
close the pinned-image gate.
