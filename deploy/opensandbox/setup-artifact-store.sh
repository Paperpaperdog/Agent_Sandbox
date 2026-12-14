#!/usr/bin/env bash
# Deploy RustFS (S3) as service/minio + publish credentials + agent registry.
# Run on the control plane after install-fsb.sh / deploy-all.sh.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"
ensure_kubeconfig

DP="${DATAPLANE_NS}"
NS="${SYSTEM_NS}"
AK="${S3_ACCESS_KEY}"
SK="${S3_SECRET_KEY}"
BUCKET="${S3_BUCKET}"
ENDPOINT="http://minio.${DP}.svc.cluster.local:9000"
CP_HOST="$(kubectl get nodes -l node-role.kubernetes.io/control-plane -o jsonpath='{.items[0].metadata.name}')"
[[ -n "$CP_HOST" ]] || CP_HOST="$(hostname -f)"

mkdir -p "${FSB_MOUNT}/minio"
chown -R 10001:10001 "${FSB_MOUNT}/minio"
kubectl get ns "$DP" >/dev/null 2>&1 || kubectl create namespace "$DP"

log "Applying RustFS Deployment (service name: minio) on ${CP_HOST}"
cat <<YAML | kubectl apply -f -
apiVersion: v1
kind: PersistentVolume
metadata:
  name: minio-local-pv
spec:
  capacity:
    storage: 200Gi
  accessModes: ["ReadWriteOnce"]
  persistentVolumeReclaimPolicy: Retain
  storageClassName: minio-local
  local:
    path: ${FSB_MOUNT}/minio
  nodeAffinity:
    required:
      nodeSelectorTerms:
      - matchExpressions:
        - key: kubernetes.io/hostname
          operator: In
          values: ["${CP_HOST}"]
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: minio-data
  namespace: ${DP}
spec:
  accessModes: ["ReadWriteOnce"]
  storageClassName: minio-local
  resources:
    requests:
      storage: 200Gi
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: minio
  namespace: ${DP}
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels:
      app: minio
  template:
    metadata:
      labels:
        app: minio
    spec:
      nodeSelector:
        kubernetes.io/hostname: ${CP_HOST}
      tolerations:
      - key: node-role.kubernetes.io/control-plane
        operator: Exists
        effect: NoSchedule
      containers:
      - name: minio
        image: ${RUSTFS_IMAGE}
        imagePullPolicy: IfNotPresent
        # Image default listens on :9000; Service name stays "minio" for stable DNS.
        env:
        - name: RUSTFS_ACCESS_KEY
          value: "${AK}"
        - name: RUSTFS_SECRET_KEY
          value: "${SK}"
        - name: MINIO_ROOT_USER
          value: "${AK}"
        - name: MINIO_ROOT_PASSWORD
          value: "${SK}"
        ports:
        - name: s3
          containerPort: 9000
        - name: console
          containerPort: 9001
        volumeMounts:
        - name: data
          mountPath: /data
      volumes:
      - name: data
        persistentVolumeClaim:
          claimName: minio-data
---
apiVersion: v1
kind: Service
metadata:
  name: minio
  namespace: ${DP}
spec:
  selector:
    app: minio
  ports:
  - name: s3
    port: 9000
    targetPort: 9000
YAML

kubectl -n "$DP" rollout status deploy/minio --timeout=300s

log "Creating bucket ${BUCKET}"
kubectl -n "$DP" delete job rustfs-mkbucket --ignore-not-found
cat <<YAML | kubectl apply -f -
apiVersion: batch/v1
kind: Job
metadata:
  name: rustfs-mkbucket
  namespace: ${DP}
spec:
  ttlSecondsAfterFinished: 180
  template:
    spec:
      restartPolicy: OnFailure
      containers:
      - name: rc
        image: ${RUSTFS_RC_IMAGE}
        imagePullPolicy: IfNotPresent
        command: ["/bin/sh", "-ec"]
        args:
        - |
          rc alias set local http://minio:9000 '${AK}' '${SK}'
          rc mb local/${BUCKET} || true
          rc ls local/
YAML
kubectl -n "$DP" wait --for=condition=complete job/rustfs-mkbucket --timeout=300s

python3 - <<PY
import hashlib, json
from pathlib import Path
host = "minio.${DP}.svc.cluster.local:9000"
endpoint = "${ENDPOINT}"
ak, sk = "${AK}", "${SK}"
ordered = [{
    "host": host,
    "username": ak,
    "password": sk,
    "writeUsername": ak,
    "writePassword": sk,
    "endpoint": endpoint,
}]
payload = json.dumps(ordered, separators=(",", ":")).encode()
revision = "sha256:" + hashlib.sha256(payload).hexdigest()
Path("/tmp/agent-registry.json").write_text(
    json.dumps({"revision": revision, "credentials": ordered}, separators=(",", ":"))
)
print(revision)
PY

kubectl -n "$NS" create secret generic fast-sandbox-agent-registry \
  --from-file=registry.json=/tmp/agent-registry.json \
  --dry-run=client -o yaml | kubectl apply -f -

for ns in "$DP" opensandbox; do
  kubectl get ns "$ns" >/dev/null 2>&1 || continue
  kubectl -n "$ns" create secret generic sandbox-oss-credentials \
    --from-literal=accessKeyId="$AK" \
    --from-literal=secretAccessKey="$SK" \
    --from-literal=endpoint="$ENDPOINT" \
    --from-literal=region=us-east-1 \
    --dry-run=client -o yaml | kubectl apply -f -
done

kubectl -n "$DP" create secret docker-registry registry-rustfs \
  --docker-server="minio.${DP}.svc.cluster.local:9000" \
  --docker-username="$AK" \
  --docker-password="$SK" \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl delete pods -n "$NS" -l app.kubernetes.io/name=firecracker-runtime --wait=false 2>/dev/null || true
kubectl delete pods -n "$NS" -l component=firecracker-runtime --wait=false 2>/dev/null || true
kubectl delete pods -n "$NS" -l app.kubernetes.io/component=firecracker-runtime --wait=false 2>/dev/null || true

log "Artifact store ready at ${ENDPOINT} bucket=${BUCKET}"
log "Next: bash apply-sandbox-pool.sh"
