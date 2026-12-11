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
SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o BatchMode=yes"

mkdir -p "$EPHEMERAL_DIR"
chmod 700 "$EPHEMERAL_DIR"

if [[ ! -f "$EPHEMERAL_KEY" ]]; then
  ssh-keygen -t ed25519 -N "" -f "$EPHEMERAL_KEY" -C "scenario-a-enoslib-reservation-$(date -u +%Y%m%dT%H%M%SZ)"
fi
chmod 600 "$EPHEMERAL_KEY"
PUB=$(cat "${EPHEMERAL_KEY}.pub")

# Clear stale host keys for this reservation's IPs (frontend known_hosts only).
if [[ -f "/home/${USER_NAME}/.ssh/known_hosts" ]]; then
  while read -r host; do
    [[ -n "$host" ]] || continue
    ssh-keygen -R "$host" -f "/home/${USER_NAME}/.ssh/known_hosts" >/dev/null 2>&1 || true
  done < all_node_list
fi

# Install ephemeral public key on every VM; leave personal authorized_keys intact.
while read -r host; do
  [[ -n "$host" ]] || continue
  ssh $SSH_OPTS "root@${host}" "mkdir -p /root/.ssh && chmod 700 /root/.ssh && touch /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys && grep -qxF '$PUB' /root/.ssh/authorized_keys || echo '$PUB' >> /root/.ssh/authorized_keys"
done < all_node_list

# Place only the ephemeral private key on each control-plane for inter-node scp.
while read -r host; do
  [[ -n "$host" ]] || continue
  scp $SSH_OPTS "$EPHEMERAL_KEY" "root@${host}:/root/.ssh/id_ed25519"
  ssh $SSH_OPTS "root@${host}" 'chmod 600 /root/.ssh/id_ed25519; printf "%s\n" "Host *" "  StrictHostKeyChecking no" "  UserKnownHostsFile /dev/null" "  IdentityFile /root/.ssh/id_ed25519" > /root/.ssh/config; chmod 600 /root/.ssh/config'
done < cp_node_list

echo "Waiting briefly for SSH/kubeconfig settle..."
sleep 5

i=0
while read -r j; do
  [[ -n "$j" ]] || continue
  ssh $SSH_OPTS "root@${j}" "scp $SSH_OPTS /root/.kube/config root@${manage}:/root/.kube/cluster${i}"
  i=$((i + 1))
done < cp_node_list

scp $SSH_OPTS cp_node_list "root@${manage}:/root/cp_node_list"
scp $SSH_OPTS all_node_list "root@${manage}:/root/all_node_list"

# Ignore ephemeral keys in git working tree noise
grep -qxF '.ephemeral_ssh/' .gitignore 2>/dev/null || echo '.ephemeral_ssh/' >> .gitignore

echo "Your Management Cluster Control Plane is $manage"
echo "Inter-node SSH uses reservation-scoped key: $EPHEMERAL_KEY"
