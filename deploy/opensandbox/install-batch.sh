#!/bin/bash
# Install OpenSandbox (umbrella chart + ingress gateway) on the current cluster.
# Run on the control-plane VM. Requires: git, helm, kubectl, openssl.
set -euo pipefail

WORKDIR="${OPENSANDBOX_WORKDIR:-$HOME/sandbox-platforms/OpenSandbox}"
REPO_URL="${OPENSANDBOX_REPO_URL:-https://github.com/opensandbox-group/OpenSandbox.git}"
REPO_REF="${OPENSANDBOX_REPO_REF:-release-1.3.0}"
SYSTEM_NS="${OPENSANDBOX_SYSTEM_NS:-opensandbox-system}"
APP_NS="${OPENSANDBOX_APP_NS:-opensandbox}"
# Scenario A VM-stratum defaults: keep OpenSandbox control-plane memory small
# enough that a Guaranteed 4Gi Agent Sandbox / Batch workload still schedules on
# a single ~16Gi EnOSlib worker. Override explicitly if you need chart defaults.
GATEWAY_REPLICAS="${OPENSANDBOX_GATEWAY_REPLICAS:-1}"
GATEWAY_MEMORY_REQUEST="${OPENSANDBOX_GATEWAY_MEMORY_REQUEST:-512Mi}"
GATEWAY_CPU_REQUEST="${OPENSANDBOX_GATEWAY_CPU_REQUEST:-100m}"
SERVER_MEMORY_REQUEST="${OPENSANDBOX_SERVER_MEMORY_REQUEST:-512Mi}"
SERVER_CPU_REQUEST="${OPENSANDBOX_SERVER_CPU_REQUEST:-100m}"
APPLY_CAPACITY_RELIEF="${OPENSANDBOX_APPLY_CAPACITY_RELIEF:-1}"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found. Run this script on the Kubernetes control plane." >&2
  exit 1
fi
if ! command -v helm >/dev/null 2>&1; then
  echo "helm not found. Install Helm 3, then re-run." >&2
  exit 1
fi
if ! command -v git >/dev/null 2>&1; then
  echo "git not found. Install git, then re-run." >&2
  exit 1
fi

mkdir -p "$(dirname "$WORKDIR")"
if [[ ! -d "$WORKDIR/.git" ]]; then
  echo "Cloning OpenSandbox into $WORKDIR ..."
  git clone "$REPO_URL" "$WORKDIR"
else
  echo "Using existing clone at $WORKDIR"
fi
cd "$WORKDIR"
git fetch --depth 1 origin "$REPO_REF"
git checkout --detach FETCH_HEAD
echo "OpenSandbox source: $(git rev-parse HEAD) (requested $REPO_REF)"

kubectl get ns "$SYSTEM_NS" >/dev/null 2>&1 || kubectl create namespace "$SYSTEM_NS"
kubectl get ns "$APP_NS" >/dev/null 2>&1 || kubectl create namespace "$APP_NS"

echo "Building umbrella chart dependencies..."
helm dependency build manifests/charts/opensandbox

echo "Applying OpenSandbox umbrella chart..."
helm template ./manifests/charts/opensandbox | kubectl apply -f -

echo "Installing ingress gateway..."
helm upgrade --install opensandbox-gateway \
  manifests/charts/ingress-gateway \
  -n "$SYSTEM_NS"

API_KEY="${OPEN_SANDBOX_API_KEY:-$(openssl rand -hex 32)}"
echo
echo "Generated/using API key (save it):"
echo "$API_KEY"
echo

TMP_CM="$(mktemp)"
kubectl get configmap opensandbox-server-config -n "$SYSTEM_NS" -o yaml >"$TMP_CM"

# Replace empty api_key = "" (or existing value) inside the ConfigMap data.
python3 - "$TMP_CM" "$API_KEY" <<'PY'
import re, sys
path, key = sys.argv[1], sys.argv[2]
text = open(path, encoding="utf-8").read()
# Match api_key = "..." inside the embedded config blob.
# Use a callable so hex API keys starting with digits cannot be parsed as
# backreferences (e.g. key "19ab..." turned \1{key} into group 19).
new, n = re.subn(
    r'(api_key\s*=\s*")[^"]*(")',
    lambda m: m.group(1) + key + m.group(2),
    text,
    count=1,
)
if n == 0:
    sys.stderr.write("Could not find api_key = \"...\" in ConfigMap YAML.\n")
    sys.exit(1)
open(path, "w", encoding="utf-8").write(new)
print(f"Updated api_key in {path}")
PY

kubectl apply -f "$TMP_CM"
rm -f "$TMP_CM"

kubectl rollout restart "deployment/opensandbox-server" -n "$SYSTEM_NS" || true
kubectl rollout status "deployment/opensandbox-server" -n "$SYSTEM_NS" --timeout=180s || true

if [[ "$APPLY_CAPACITY_RELIEF" == "1" ]]; then
  echo "Applying Scenario A capacity relief on OpenSandbox control plane:"
  echo "  gateway replicas=$GATEWAY_REPLICAS request=${GATEWAY_CPU_REQUEST}/${GATEWAY_MEMORY_REQUEST}"
  echo "  server request=${SERVER_CPU_REQUEST}/${SERVER_MEMORY_REQUEST}"
  kubectl -n "$SYSTEM_NS" scale "deploy/opensandbox-ingress-gateway" --replicas="$GATEWAY_REPLICAS"
  kubectl -n "$SYSTEM_NS" patch "deploy/opensandbox-ingress-gateway" --type=strategic -p \
    "{\"spec\":{\"template\":{\"spec\":{\"containers\":[{\"name\":\"main\",\"resources\":{\"requests\":{\"cpu\":\"${GATEWAY_CPU_REQUEST}\",\"memory\":\"${GATEWAY_MEMORY_REQUEST}\"}}}]}}}}"
  kubectl -n "$SYSTEM_NS" patch "deploy/opensandbox-server" --type=strategic -p \
    "{\"spec\":{\"template\":{\"spec\":{\"containers\":[{\"name\":\"main\",\"resources\":{\"requests\":{\"cpu\":\"${SERVER_CPU_REQUEST}\",\"memory\":\"${SERVER_MEMORY_REQUEST}\"}}}]}}}}"
  kubectl -n "$SYSTEM_NS" rollout status "deploy/opensandbox-ingress-gateway" --timeout=180s || true
  kubectl -n "$SYSTEM_NS" rollout status "deploy/opensandbox-server" --timeout=180s || true
fi

echo
echo "Pods in $SYSTEM_NS:"
kubectl get pods -n "$SYSTEM_NS"
echo
echo "CRDs:"
kubectl get crd | grep -i sandbox || true
echo
echo "Next:"
echo "  kubectl port-forward svc/opensandbox-server -n $SYSTEM_NS 8080:80 &"
echo "  curl http://localhost:8080/health"
echo "  export OPEN_SANDBOX_API_KEY=$API_KEY"
echo "  python3 examples/first_sandbox.py"
