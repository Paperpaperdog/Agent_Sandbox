#!/bin/bash
# Prepare management access after EnOSlib kubeadm deploy.
# Uses a reservation-scoped ephemeral SSH key — does NOT copy the operator's
# long-lived personal private key onto ephemeral VMs.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]:-$0}")"

manage=$(awk NR==1 cp_node_list)
USER_NAME=$(whoami)
EPHEMERAL_DIR="$(pwd)/.ephemeral_ssh"
EPHEMERAL_KEY="$EPHEMERAL_DIR/id_ed25519_reservation"
# Bootstrap uses the EnOSlib cloud-init key already on the VMs (typically
# ~/.ssh/id_rsa). Do not copy that private key onto the VMs; only use it from
# the frontend to install the reservation-scoped ephemeral key.
BOOTSTRAP_KEY="${BOOTSTRAP_SSH_KEY:-/home/${USER_NAME}/.ssh/id_rsa}"
SSH_BOOTSTRAP=(-i "${BOOTSTRAP_KEY}" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o BatchMode=yes)
SSH_EPHEMERAL=(-i "${EPHEMERAL_KEY}" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o BatchMode=yes)
# CP VMs do not have the frontend bootstrap private key. Inter-node SSH must
# use the reservation ephemeral key with IdentitiesOnly — relying on
# ~/.ssh/config alone previously caused Permission denied (publickey).
CP_TO_WORKER_SSH='ssh -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR'

mkdir -p "$EPHEMERAL_DIR"
chmod 700 "$EPHEMERAL_DIR"

# Always mint a fresh reservation-scoped key so a prior failed prepare cannot
# leave a mismatched private key on the CP while authorized_keys diverged.
rm -f "$EPHEMERAL_KEY" "${EPHEMERAL_KEY}.pub"
ssh-keygen -t ed25519 -N "" -f "$EPHEMERAL_KEY" -C "scenario-a-enoslib-reservation-$(date -u +%Y%m%dT%H%M%SZ)"
chmod 600 "$EPHEMERAL_KEY"
PUB=$(cat "${EPHEMERAL_KEY}.pub")

if [[ ! -f "$BOOTSTRAP_KEY" ]]; then
  echo "ERROR: bootstrap SSH key missing: $BOOTSTRAP_KEY" >&2
  exit 1
fi

# Clear stale host keys for this reservation's IPs (frontend known_hosts only).
if [[ -f "/home/${USER_NAME}/.ssh/known_hosts" ]]; then
  while read -r host; do
    [[ -n "$host" ]] || continue
    ssh-keygen -R "$host" -f "/home/${USER_NAME}/.ssh/known_hosts" >/dev/null 2>&1 || true
  done < all_node_list
fi

install_ephemeral_pubkey() {
  local host=$1
  ssh "${SSH_BOOTSTRAP[@]}" "root@${host}" \
    "mkdir -p /root/.ssh && chmod 700 /root/.ssh && touch /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys && grep -qxF '$PUB' /root/.ssh/authorized_keys || echo '$PUB' >> /root/.ssh/authorized_keys"
}

# Install ephemeral public key on every VM; leave personal authorized_keys intact.
while read -r host; do
  [[ -n "$host" ]] || continue
  install_ephemeral_pubkey "$host"
done < all_node_list

# Verify ephemeral auth to every node before continuing.
while read -r host; do
  [[ -n "$host" ]] || continue
  if ! ssh "${SSH_EPHEMERAL[@]}" "root@${host}" 'hostname'; then
    echo "ERROR: ephemeral SSH failed to root@${host}" >&2
    exit 1
  fi
done < all_node_list

# Place only the ephemeral private key on each control-plane for inter-node scp.
while read -r host; do
  [[ -n "$host" ]] || continue
  scp "${SSH_EPHEMERAL[@]}" "$EPHEMERAL_KEY" "root@${host}:/root/.ssh/id_ed25519"
  ssh "${SSH_EPHEMERAL[@]}" "root@${host}" \
    'chmod 600 /root/.ssh/id_ed25519
     printf "%s\n" "Host *" "  StrictHostKeyChecking no" "  UserKnownHostsFile /dev/null" "  IdentitiesOnly yes" "  IdentityFile /root/.ssh/id_ed25519" > /root/.ssh/config
     chmod 600 /root/.ssh/config
     test -f /root/.ssh/id_ed25519'
done < cp_node_list

# Verify CP -> worker SSH with an explicit -i (do not rely on config alone).
# Retry: worker sshd can briefly reject right after key install.
while read -r worker; do
  [[ -n "$worker" ]] || continue
  [[ "$worker" == "$manage" ]] && continue
  ok=0
  for attempt in 1 2 3 4 5; do
    # Re-assert pubkey on worker in case of race with cloud-init.
    install_ephemeral_pubkey "$worker" || true
    if ssh "${SSH_EPHEMERAL[@]}" "root@${manage}" \
      "${CP_TO_WORKER_SSH} root@${worker} hostname"; then
      ok=1
      break
    fi
    echo "WARN: CP->worker SSH attempt ${attempt}/5 failed (${manage} -> ${worker}); retrying..." >&2
    sleep $((attempt * 2))
  done
  if [[ "$ok" -ne 1 ]]; then
    echo "ERROR: CP->worker ephemeral SSH failed (${manage} -> ${worker})" >&2
    ssh "${SSH_EPHEMERAL[@]}" "root@${manage}" \
      'ls -la /root/.ssh; echo ---; cat /root/.ssh/config' >&2 || true
    ssh "${SSH_EPHEMERAL[@]}" "root@${worker}" \
      'ls -la /root/.ssh; echo ---; wc -l /root/.ssh/authorized_keys' >&2 || true
    exit 1
  fi
done < all_node_list

echo "Waiting briefly for SSH/kubeconfig settle..."
sleep 5

i=0
while read -r j; do
  [[ -n "$j" ]] || continue
  ssh "${SSH_EPHEMERAL[@]}" "root@${j}" \
    "${CP_TO_WORKER_SSH} root@${manage} mkdir -p /root/.kube"
  ssh "${SSH_EPHEMERAL[@]}" "root@${j}" \
    "scp -i /root/.ssh/id_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR /root/.kube/config root@${manage}:/root/.kube/cluster${i}"
  i=$((i + 1))
done < cp_node_list

scp "${SSH_EPHEMERAL[@]}" cp_node_list "root@${manage}:/root/cp_node_list"
scp "${SSH_EPHEMERAL[@]}" all_node_list "root@${manage}:/root/all_node_list"

# Ignore ephemeral keys in git working tree noise
grep -qxF '.ephemeral_ssh/' .gitignore 2>/dev/null || echo '.ephemeral_ssh/' >> .gitignore

echo "Your Management Cluster Control Plane is $manage"
echo "Inter-node SSH uses reservation-scoped key: $EPHEMERAL_KEY"
