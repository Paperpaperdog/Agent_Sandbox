#!/usr/bin/env bash
# Apply Firecracker SandboxPool with egress actionHandlers (required by server create).
# Do NOT define a firecracker-state volume — the controller injects it.
set -euo pipefail
# shellcheck disable=SC1091
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/lib.sh"
ensure_kubeconfig

DP="${DATAPLANE_NS}"
POOL="${POOL_NAME}"
POOL_MIN="${POOL_MIN:-2}"
POOL_MAX="${POOL_MAX:-2}"
POOL_MAX_SANDBOXES_PER_POD="${POOL_MAX_SANDBOXES_PER_POD:-5}"
POOL_SANDBOX_CPU="${POOL_SANDBOX_CPU:-1}"
POOL_SANDBOX_MEMORY="${POOL_SANDBOX_MEMORY:-512Mi}"
POOL_SANDBOX_PIDS="${POOL_SANDBOX_PIDS:-128}"
FASTLET_CPU_REQUEST="${FASTLET_CPU_REQUEST:-500m}"
FASTLET_MEMORY_REQUEST="${FASTLET_MEMORY_REQUEST:-1Gi}"
FASTLET_CPU_LIMIT="${FASTLET_CPU_LIMIT:-4}"
FASTLET_MEMORY_LIMIT="${FASTLET_MEMORY_LIMIT:-8Gi}"
SNAPSHOT_SPILL_SIZE="${SNAPSHOT_SPILL_SIZE:-4Gi}"

# Ensure publish secret exists where templates land
kubectl -n "$DP" get secret sandbox-oss-credentials >/dev/null 2>&1 || \
  die "missing sandbox-oss-credentials in ${DP}; run setup-artifact-store.sh first"

log "Applying SandboxPool ${DP}/${POOL}"
cat <<YAML | kubectl apply -f -
apiVersion: sandbox.fast.io/v1alpha2
kind: SandboxPool
metadata:
  name: ${POOL}
  namespace: ${DP}
spec:
  runtime: firecracker
  capacity:
    poolMin: ${POOL_MIN}
    poolMax: ${POOL_MAX}
    bufferMin: 0
    bufferMax: 0
  maxSandboxesPerPod: ${POOL_MAX_SANDBOXES_PER_POD}
  sandboxResources:
    cpu: "${POOL_SANDBOX_CPU}"
    memory: ${POOL_SANDBOX_MEMORY}
    pids: ${POOL_SANDBOX_PIDS}
  infraComponents:
  - name: egress
    delivery: host-process
    process:
      command: ["/bin/egress"]
      healthCheck:
        tcpConnect: {}
        timeoutSeconds: 10
    endpoint:
      protocol: HTTP
      port: 18080
  actionHandlers:
  - name: egress
    targetHTTPPort: 18080
    hooks: [sandbox.runtime-ready, sandbox.data-plane-ready]
  fastletTemplate:
    spec:
      containers:
      - name: fastlet
        image: ${FASTLET_IMAGE}
        imagePullPolicy: IfNotPresent
        env:
        - name: FAST_SANDBOX_RUNTIME_AGENT_SOCKET
          value: /run/fast-sandbox/firecracker/runtime.sock
        - name: FAST_SANDBOX_SNAPSHOT_SPILL_DIR
          value: /spill
        volumeMounts:
        - name: agent-socket
          mountPath: /run/fast-sandbox/firecracker
        - name: snapshot-spill
          mountPath: /spill
        resources:
          requests:
            cpu: ${FASTLET_CPU_REQUEST}
            memory: ${FASTLET_MEMORY_REQUEST}
          limits:
            cpu: "${FASTLET_CPU_LIMIT}"
            memory: ${FASTLET_MEMORY_LIMIT}
      - name: egress
        image: ${EGRESS_IMAGE}
        imagePullPolicy: IfNotPresent
        env:
        - name: OPENSANDBOX_EGRESS_PROFILE
          value: "fast-sandbox"
        - name: OPENSANDBOX_EGRESS_MODE
          value: "dns+nft"
        - name: OPENSANDBOX_EGRESS_VAULT_DIR
          value: /var/lib/opensandbox-egress/vault
        - name: OPENSANDBOX_EGRESS_POLICY_DIR
          value: /var/lib/opensandbox-egress/policy
        volumeMounts:
        - name: egress-vault
          mountPath: /var/lib/opensandbox-egress
        - name: firecracker-state
          mountPath: /var/lib/fast-sandbox/firecracker
        securityContext:
          capabilities:
            add: [NET_ADMIN, NET_RAW]
        resources:
          requests:
            cpu: 100m
            memory: 64Mi
          limits:
            cpu: 500m
            memory: 256Mi
      volumes:
      - name: agent-socket
        hostPath:
          path: /run/fast-sandbox/firecracker
          type: DirectoryOrCreate
      - name: snapshot-spill
        emptyDir:
          medium: Memory
          sizeLimit: ${SNAPSHOT_SPILL_SIZE}
      - name: egress-vault
        emptyDir: {}
      nodeSelector:
        fast-sandbox.io/firecracker-node: "true"
      tolerations:
      - key: node-role.kubernetes.io/control-plane
        operator: Exists
        effect: NoSchedule
      affinity:
        podAntiAffinity:
          preferredDuringSchedulingIgnoredDuringExecution:
          - weight: 100
            podAffinityTerm:
              labelSelector:
                matchLabels:
                  app: sandbox-fastlet
              topologyKey: kubernetes.io/hostname
YAML

wait_pool_ready "$DP" "$POOL" 72
kubectl get sandboxpool "$POOL" -n "$DP" -o wide
kubectl get pods -n "$DP" -o wide
log "Next: bash smoke-fsb.sh"
