# Live validation BLOCKED — 10 December 2026

**Branch tip:** `11dc296072cd89943d9dc5d90f4dabd1df78f779`  
**Host:** `frennes` (Rennes frontend)  
**Checked:** 2026-12-10T13:35Z

## Why blocked

| Check | Result |
| --- | --- |
| `oarstat -u bjin` | empty — no authorized job |
| `/etc/kubernetes/admin.conf` | absent |
| `kubectl` on frontend | not installed (expected; runs on CP VM) |
| Leftover EnOSlib CP `10.158.4.1` | ping/SSH timeout — previous cluster gone |
| Offline unit tests at tip | **69 OK** |
| QCOW2 `~/images/debian13-k8s-large.qcow2` | present |
| GHCR manifest probe (unauthenticated curl) | HTTP 401 (Bearer required); confirm pull on CP with `crictl`/`ctr` after deploy |

No live Native Pod / Substrate cells were started. No new OAR reservation was created.

## Exact commands to resume (authorized operator)

Run on Rennes frontend after you authorize a new EnOSlib job. Do **not** mix
`oarsub -I` with `01-deploy.sh` (EnOSlib creates its own reservation).

### A. Deploy Kubernetes (EnOSlib)

```bash
ssh -J bjin@access.grid5000.fr bjin@rennes
cd ~/Agent_Sandbox
git fetch origin
git checkout feat/scenario-a-ghcr-campaign-2026-12-10
git reset --hard 11dc296072cd89943d9dc5d90f4dabd1df78f779

cd ~/Agent_Sandbox/deploy/cluster-enoslib
# Confirm walltime/nodes in 00-config.toml (currently duration=12:00:00, paradoxe, 1 host + 1 worker VM)
cat 00-config.toml
source ~/venvs/g5k/bin/activate
bash 01-deploy.sh
bash 02-prepare.sh
CP=$(cat cp_node_list)
echo "control plane: $CP"
ssh root@$CP 'kubectl get nodes -o wide; kubectl get pods -A | head'
```

### B. Deploy Substrate on the Ready cluster

```bash
# From frontend, sync repo onto CP if needed, then on CP:
ssh root@$(cat ~/Agent_Sandbox/deploy/cluster-enoslib/cp_node_list)
# Ensure ~/Agent_Sandbox is present on CP (rsync from frontend if missing):
#   rsync -a ~/Agent_Sandbox/ root@$CP:~/Agent_Sandbox/
cd ~/Agent_Sandbox/deploy/substrate
bash deploy-all.sh
kubectl-ate version
```

### C. Preflight (on control plane)

```bash
export KUBECONFIG=/etc/kubernetes/admin.conf
export PYTHONPATH=~/Agent_Sandbox
cd ~/Agent_Sandbox

# Image pull + identity
IMAGE='ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b'
ctr -n k8s.io images pull "$IMAGE"   # or crictl pull
ctr -n k8s.io images ls | grep 6103c724 || true

# Worker SSH + cgroup v2 (pick a Ready worker InternalIP)
kubectl get nodes -o wide
ssh root@<worker-ip> 'ls /sys/fs/cgroup/kubepods | head; mount | grep cgroup2'

# Offline tests again on CP (optional sanity)
PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v
```

### D. Four sequential validation cells (stop on FAIL/BLOCKED)

```bash
export PYTHONPATH=~/Agent_Sandbox
export KUBECONFIG=/etc/kubernetes/admin.conf
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
OUT_ROOT="results/scenario_a_ghcr_validation_$(date -u +%Y%m%dT%H%M%SZ)"
PRESERVE_DIR="$HOME/preserve/scenario_a_ghcr_validation_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT_ROOT" "$PRESERVE_DIR"

# Prefer matrix runner for NP+Substrate only (partial validation; does NOT authorize full 5-platform repeats)
PLATFORMS="native_pod substrate" MODES="reference idle" \
  STOP_ON_FAIL=1 REQUIRE_TRACE=1 \
  CONFIG="$CONFIG" OUT_ROOT="$OUT_ROOT" PRESERVE_DIR="$PRESERVE_DIR" \
  ./benchmark/scripts/run_controlled_matrix.sh validation

# After each cell (or on stop), inspect:
#   $OUT_ROOT/*.acceptance.json
#   $OUT_ROOT/*/events.jsonl
#   $OUT_ROOT/*/run_meta.json
#   $OUT_ROOT/validation_gate.json   # full_campaign_gate will be false for this partial set
```

Manual equivalent (same order, stop on non-PASS):

```bash
for cell in \
  "native_pod reference" \
  "native_pod idle" \
  "substrate reference" \
  "substrate idle"
do
  set -- $cell
  DIR="$OUT_ROOT/${1}_${2}_s1"
  python3 -m benchmark.run --platform "$1" --mode "$2" \
    --workload-variant ghcr_status_api \
    --config "$CONFIG" --kubeconfig "$KUBECONFIG" \
    --run-dir "$DIR" >"$DIR.console.log" 2>&1
  echo $? >"$DIR.exit_code"
  python3 -m benchmark.scripts.check_acceptance "$DIR" --mode "$2" \
    | tee "$DIR.acceptance.json"
  # stop if acceptance exit != 0
done
rsync -a "$OUT_ROOT"/ "$PRESERVE_DIR"/
# Also copy PRESERVE_DIR off the reservation (frontend NFS home is safer than ephemeral VM disks)
```

### E. After PASS (or after diagnosis)

- Copy `$PRESERVE_DIR` to frontend home / durable storage before walltime ends.
- Update `research/weeks/week-06-07/scenario_a_ghcr_campaign_progress_2026-12-10.md` with actual verdicts and artifact paths.
- Commit sanitized logs only (no tokens, no large OCI tars).
- Do **not** set `APPROVE_REPEATS=1` until a **five-platform** gate is PASS.
