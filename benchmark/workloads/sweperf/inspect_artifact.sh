#!/usr/bin/env bash
# Pull, inspect and extract the pinned SWE-perf django-11099 artifact.
# Does not invent trace contents. Leaves credentials and redistributed
# artifacts out of git (see .gitignore for trace.json / .cache/).

set -o errexit
set -o nounset
set -o pipefail

ROOT=$(cd -- "$(dirname -- "$0")" && pwd)
CACHE="$ROOT/.cache"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
RUN_DIR="$CACHE/run-$STAMP"
IMAGE_REF=${IMAGE_REF:-${SWEPERF_IMAGE_REF:-'us-docker.pkg.dev/gke-substrate-release/benchmark/sweperf@sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea'}}
IMAGE_DIGEST='sha256:7e4baaf61a7482d6d09e2fcccecd1529f47488aa52821d507cc8d6ad0ba31eea'
TASK_NAME='django-11099'
EXPECTED_STEPS=15
# Prefer a user-space Cloud SDK if present (does not print secrets).
export PATH="${HOME}/tools/google-cloud-sdk/bin:${HOME}/.local/bin:${PATH}"

mkdir -p "$RUN_DIR"
LOG="$RUN_DIR/inspect.log"
TRACE_OUT="$ROOT/trace.json"
PROVENANCE_OUT="$ROOT/provenance.json"

log() {
  printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$LOG"
}

fail_soft() {
  log "BLOCKER: $*"
  printf '%s\n' "$*" >"$RUN_DIR/blocker.txt"
}

write_provenance() {
  local status=$1
  local detail=$2
  python3 - "$PROVENANCE_OUT" "$status" "$detail" "$IMAGE_REF" "$IMAGE_DIGEST" "$TASK_NAME" "$EXPECTED_STEPS" "$RUN_DIR" <<'PY'
import json, os, platform, socket, sys, datetime
out, status, detail, image, digest, task, steps, run_dir = sys.argv[1:9]
payload = {
  "task": task,
  "expected_steps_from_catalog": int(steps),
  "image_ref": image,
  "image_digest": digest,
  "catalog_source": "https://github.com/agent-substrate/substrate/blob/7319f1afa2ac90c8224117463f13f7bf782f63ac/benchmarking/workloads/manifests/sweperf/sweperf-images.json",
  "replay_source": "https://github.com/gke-labs/sweperf/blob/c30c0d6d347d5715a48c543992f90363659fc6ef/generate-images/replay.py",
  "host": socket.gethostname(),
  "arch": platform.machine(),
  "platform": platform.platform(),
  "inspected_at_utc": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
  "status": status,
  "detail": detail,
  "run_dir": run_dir,
  "trace_path": os.path.join(os.path.dirname(out), "trace.json"),
  "trace_present": os.path.isfile(os.path.join(os.path.dirname(out), "trace.json")),
  "docker_available": False,
  "registry_anonymous_pull": "unauthorized",
}
# Fill runtime discovery fields if present.
meta_path = os.path.join(run_dir, "image-inspect.json")
if os.path.isfile(meta_path):
    with open(meta_path, "r", encoding="utf-8") as f:
        payload["docker_inspect"] = json.load(f)
blocker = os.path.join(run_dir, "blocker.txt")
if os.path.isfile(blocker):
    payload["blocker"] = open(blocker, encoding="utf-8").read().strip()
trace = os.path.join(os.path.dirname(out), "trace.json")
if os.path.isfile(trace):
    import hashlib
    h = hashlib.sha256()
    with open(trace, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    payload["trace_sha256"] = h.hexdigest()
    with open(trace, "r", encoding="utf-8") as f:
        data = json.load(f)
    payload["trace_entry_count"] = len(data) if isinstance(data, list) else None
with open(out, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2, sort_keys=True)
    f.write("\n")
print(out)
PY
}

log "task=$TASK_NAME image=$IMAGE_REF"
log "run_dir=$RUN_DIR"
uname -a | tee -a "$LOG" >/dev/null
df -h . /tmp 2>/dev/null | tee -a "$LOG" >/dev/null || true

# Probe anonymous registry access (does not claim success).
set +o errexit
curl -sS -o "$RUN_DIR/registry-anonymous.json" -w 'registry_http=%{http_code}\n' \
  "https://us-docker.pkg.dev/v2/gke-substrate-release/benchmark/sweperf/manifests/${IMAGE_DIGEST}" \
  | tee -a "$LOG"
set -o errexit

if ! command -v docker >/dev/null 2>&1; then
  fail_soft "docker not found on $(hostname); cannot pull or extract ${TASK_NAME}"
  write_provenance "blocked_no_docker" "Install/use a Docker-capable host or Grid'5000 worker with credentials, then re-run."
  log "Wrote $PROVENANCE_OUT"
  exit 2
fi

log "docker available: $(command -v docker)"
set +o errexit
docker pull "$IMAGE_REF" >"$RUN_DIR/docker-pull.log" 2>&1
pull_status=$?
set -o errexit
cat "$RUN_DIR/docker-pull.log" | tee -a "$LOG" >/dev/null
if [[ "$pull_status" -ne 0 ]]; then
  fail_soft "docker pull failed (exit $pull_status); registry likely requires GCP/Artifact Registry credentials"
  write_provenance "blocked_registry_auth" "Authenticate to us-docker.pkg.dev (gcloud auth configure-docker) or obtain an authorized mirror, then re-run."
  log "Wrote $PROVENANCE_OUT"
  exit 3
fi

docker image inspect "$IMAGE_REF" >"$RUN_DIR/image-inspect.json"
CID=$(docker create "$IMAGE_REF")
cleanup() { docker rm -f "$CID" >/dev/null 2>&1 || true; }
trap cleanup EXIT

# Confirm expected path before copying.
if docker cp "$CID:/trace.json" "$TRACE_OUT" 2>"$RUN_DIR/docker-cp.err"; then
  log "extracted /trace.json -> $TRACE_OUT"
else
  fail_soft "docker cp /trace.json failed; see $RUN_DIR/docker-cp.err — inspect image filesystem before guessing alternate paths"
  write_provenance "blocked_trace_path" "Image pulled but /trace.json was not copied; inspect Config.Cmd/Env and filesystem layout."
  exit 4
fi

python3 - "$TRACE_OUT" "$EXPECTED_STEPS" "$RUN_DIR/trace-summary.json" <<'PY'
import json, sys
path, expected, out = sys.argv[1:4]
with open(path, encoding="utf-8") as f:
    data = json.load(f)
if not isinstance(data, list):
    raise SystemExit(f"trace.json is not a list: {type(data)}")
rows = []
for idx, item in enumerate(data, start=1):
    if isinstance(item, dict):
        cmd = item.get("command", "")
        sleep = item.get("sleep")
    else:
        cmd = str(item)
        sleep = None
    cycle = ((idx - 1) // 4) + 1
    if idx >= 13:
        cycle = 4
    rows.append({
        "step": idx,
        "cycle_guess_by_protocol": cycle,
        "command": cmd,
        "sleep": sleep,
        "command_len": len(cmd),
        "empty": not str(cmd).strip(),
    })
summary = {
    "entry_count": len(data),
    "expected_steps": int(expected),
    "matches_expected": len(data) == int(expected),
    "steps": rows,
}
with open(out, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)
    f.write("\n")
print(json.dumps({"entry_count": len(data), "matches_expected": len(data) == int(expected)}))
PY

write_provenance "ok" "Image pulled and /trace.json extracted."
log "SUCCESS: provenance=$PROVENANCE_OUT trace=$TRACE_OUT"
