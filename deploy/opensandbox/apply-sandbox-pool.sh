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

# Ensure publish secret exists where templates land
kubectl -n "$DP" get secret sandbox-oss-credentials >/dev/null 2>&1 || \
  die "missing sandbox-oss-credentials in ${DP}; run 05-setup-artifact-store.sh first"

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
    poolMin: 2
    poolMax: 2
    bufferMin: 0
    bufferMax: 0
  maxSandboxesPerPod: 5
  sandboxResources:
    cpu: "1"
    memory: 512Mi
    pids: 128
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
            cpu: 500m
            memory: 1Gi
          limits:
            cpu: "4"
            memory: 8Gi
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
          sizeLimit: 4Gi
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
log "Next: bash 07-smoke-fsb.sh"
