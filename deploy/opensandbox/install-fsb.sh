#!/usr/bin/env bash
# Install OpenSandbox umbrella + Fast Sandbox on the control plane.
# Requires: kubectl, helm, git, openssl. Run as root with admin kubeconfig.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"
ensure_kubeconfig
require_cmd kubectl
require_cmd helm
require_cmd git
require_cmd openssl

WORKDIR="${OPENSANDBOX_WORKDIR}"
OPENSANDBOX_REPO_REF="${OPENSANDBOX_REPO_REF:-release-1.3.0}"
mkdir -p "$(dirname "$WORKDIR")"
if [[ ! -d "${WORKDIR}/.git" ]]; then
  log "Cloning OpenSandbox -> ${WORKDIR}"
  git clone "${OPENSANDBOX_REPO_URL}" "$WORKDIR"
else
  log "Using existing clone ${WORKDIR}"
fi
cd "$WORKDIR"
git fetch --depth 1 origin "${OPENSANDBOX_REPO_REF}"
git checkout --detach FETCH_HEAD
log "OpenSandbox source: $(git rev-parse HEAD) (requested ${OPENSANDBOX_REPO_REF})"

kubectl get ns "${SYSTEM_NS}" >/dev/null 2>&1 || kubectl create namespace "${SYSTEM_NS}"
kubectl get ns "${DATAPLANE_NS}" >/dev/null 2>&1 || kubectl create namespace "${DATAPLANE_NS}"
# BatchSandbox default ns still useful for non-fsb smoke
kubectl get ns opensandbox >/dev/null 2>&1 || kubectl create namespace opensandbox

API_KEY="${OPEN_SANDBOX_API_KEY:-$(openssl rand -hex 32)}"
SIGN_KEY="${OPEN_SANDBOX_SIGN_KEY:-$(openssl rand -base64 32 | tr -d '\n')}"
echo "$API_KEY" >/root/opensandbox-api-key.txt
chmod 600 /root/opensandbox-api-key.txt
log "API key saved to /root/opensandbox-api-key.txt"

ENDPOINT="http://minio.${DATAPLANE_NS}.svc.cluster.local:9000"
STORE="s3://${S3_BUCKET}/publish"

# Empty compiled registry so firecracker-runtime can start before 05 wires RustFS.
python3 - <<'PY'
import hashlib, json
from pathlib import Path
payload = b"[]"
revision = "sha256:" + hashlib.sha256(payload).hexdigest()
Path("/tmp/agent-registry.json").write_text(
    json.dumps({"revision": revision, "credentials": []}, separators=(",", ":"))
)
print(revision)
PY
kubectl -n "${SYSTEM_NS}" create secret generic fast-sandbox-agent-registry \
  --from-file=registry.json=/tmp/agent-registry.json \
  --dry-run=client -o yaml | kubectl apply -f -

VALUES="$(mktemp)"
cat >"$VALUES" <<YAML
ingress-gateway:
  enabled: true
  gateway:
    providerType: fast-sandbox
    fastpathEndpoint: fast-sandbox-fastpath.${SYSTEM_NS}.svc:9090
    secureAccess:
      keys:
        - key_id: "a"
          key: "${SIGN_KEY}"
opensandbox-server:
  server:
    gateway:
      enabled: true
      host: opensandbox-ingress-gateway.${SYSTEM_NS}.svc
      secureAccess:
        activeKey: "a"
        keys:
          - key_id: "a"
            key: "${SIGN_KEY}"
  configToml: |
    [server]
    host = "0.0.0.0"
    port = 80
    api_key = "${API_KEY}"

    [log]
    level = "INFO"

    [runtime]
    type = "kubernetes"
    execd_image = "${EXECD_IMAGE}"

    [kubernetes]
    kubeconfig_path = ""
    namespace = "${DATAPLANE_NS}"
    informer_resync_seconds = 300
    informer_watch_timeout_seconds = 60
    workload_provider = "batchsandbox"
    batchsandbox_template_file = "/etc/opensandbox/example.batchsandbox-template.yaml"
    fastpath_endpoint = "fast-sandbox-fastpath.${SYSTEM_NS}.svc:9090"
    fastpath_resource_pool = "${POOL_NAME}"
    template_s3_publish_secret = "sandbox-oss-credentials"

    [egress]
    image = "${EGRESS_IMAGE}"
    mode = "dns+nft"

    [ingress]
    mode = "gateway"

    gateway.address = "opensandbox-ingress-gateway.${SYSTEM_NS}.svc"
    gateway.route.mode = "header"

    [ingress.secure_access]
    active_key = "a"
    [[ingress.secure_access.keys]]
    key_id = "a"
    key = "${SIGN_KEY}"
fast-sandbox:
  enabled: true
  artifactStore:
    store: "${STORE}"
    endpoint: "${ENDPOINT}"
YAML

log "Building chart dependencies"
helm dependency build manifests/charts/opensandbox >/dev/null

log "helm upgrade --install opensandbox"
helm upgrade --install opensandbox manifests/charts/opensandbox \
  --namespace "${SYSTEM_NS}" \
  -f "$VALUES" \
  --timeout 15m --wait=false
rm -f "$VALUES"

kubectl rollout status deployment/opensandbox-server -n "${SYSTEM_NS}" --timeout=300s
kubectl rollout status deployment/fast-sandbox-controller -n "${SYSTEM_NS}" --timeout=300s || true
kubectl rollout status daemonset -l app.kubernetes.io/name=firecracker-runtime -n "${SYSTEM_NS}" --timeout=300s || \
  kubectl rollout status daemonset -n "${SYSTEM_NS}" --timeout=300s 2>/dev/null || true

# Wait for FirecrackerReady labels (runtime readiness loop)
log "Waiting for FirecrackerReady on nodes..."
for i in $(seq 1 60); do
  n="$(kubectl get nodes -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sum(1 for n in d["items"] for c in n.get("status",{}).get("conditions",[]) if c.get("type")=="FirecrackerReady" and c.get("status")=="True"))')"
  log "FirecrackerReady nodes=${n} (${i}/60)"
  [[ "$n" -ge 1 ]] && break
  sleep 5
done

kubectl get pods -n "${SYSTEM_NS}" -o wide
kubectl get nodes --show-labels | head -5 || true
log "Next: bash 05-setup-artifact-store.sh"
