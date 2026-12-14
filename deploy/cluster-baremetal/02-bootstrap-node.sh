#!/usr/bin/env bash
# Bootstrap one bare-metal Grid'5000 node for kubeadm + Fast Sandbox.
# Run as root on each reserved node after kadeploy.
set -euo pipefail

K8S_VERSION="${K8S_VERSION:-1.31}"
XFS_DEVICE="${XFS_DEVICE:-/dev/sdb}"
FSB_MOUNT="${FSB_MOUNT:-/var/lib/fast-sandbox}"

export DEBIAN_FRONTEND=noninteractive

swapoff -a || true
sed -i '/\sswap\s/ s/^/#/' /etc/fstab || true

modprobe br_netfilter || true
modprobe overlay || true
cat >/etc/modules-load.d/k8s.conf <<'EOF'
overlay
br_netfilter
EOF
cat >/etc/sysctl.d/99-kubernetes-cri.conf <<'EOF'
net.bridge.bridge-nf-call-iptables  = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward                 = 1
fs.inotify.max_user_instances       = 8192
fs.inotify.max_user_watches         = 524288
EOF
sysctl --system >/dev/null

# Drop any previous pkgs.k8s.io source that fails Debian 13 signature policy.
rm -f /etc/apt/sources.list.d/kubernetes.list
apt-get update -qq
apt-get install -y -qq apt-transport-https ca-certificates curl gpg xfsprogs \
  containerd iptables conntrack ebtables socat jq openssl git \
  python3 python3-venv python3-pip

# Local XFS volume for Fast Sandbox state (reflink-capable).
if [[ -b "$XFS_DEVICE" ]]; then
  if ! findmnt "$FSB_MOUNT" >/dev/null 2>&1; then
    FSTYPE="$(blkid -s TYPE -o value "$XFS_DEVICE" 2>/dev/null || true)"
    if [[ "$FSTYPE" != "xfs" ]]; then
      mkfs.xfs -f -m reflink=1,crc=1 "$XFS_DEVICE"
    fi
    mkdir -p "$FSB_MOUNT"
    UUID=$(blkid -s UUID -o value "$XFS_DEVICE")
    sed -i "\|${FSB_MOUNT}|d" /etc/fstab
    echo "UUID=$UUID $FSB_MOUNT xfs defaults,nofail 0 2" >>/etc/fstab
    mount "$FSB_MOUNT" || mount "$XFS_DEVICE" "$FSB_MOUNT"
  fi
  mkdir -p "$FSB_MOUNT/firecracker"
  # Reflink probe
  touch "$FSB_MOUNT/.reflink-src"
  if cp --reflink=always "$FSB_MOUNT/.reflink-src" "$FSB_MOUNT/.reflink-dst" 2>/dev/null; then
    echo "XFS reflink: OK on $FSB_MOUNT"
  else
    echo "WARN: reflink probe failed on $FSB_MOUNT" >&2
  fi
  rm -f "$FSB_MOUNT/.reflink-src" "$FSB_MOUNT/.reflink-dst"
fi

mkdir -p /etc/containerd
containerd config default >/etc/containerd/config.toml
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' /etc/containerd/config.toml
# Cilium (and most kubeadm CNIs) install under /opt/cni/bin; Debian containerd
# defaults to /usr/lib/cni and leaves nodes NotReady until corrected.
sed -i 's|bin_dir = "/usr/lib/cni"|bin_dir = "/opt/cni/bin"|' /etc/containerd/config.toml
systemctl enable --now containerd
systemctl restart containerd

# Debian 13 rejects pkgs.k8s.io OpenPGP v3 signatures via sqv. Install
# released static binaries instead of the apt repository.
K8S_PATCH="${K8S_PATCH:-v1.31.13}"
cd /tmp
for bin in kubeadm kubelet kubectl; do
  curl -fsSLo "/usr/local/bin/$bin" "https://dl.k8s.io/release/${K8S_PATCH}/bin/linux/amd64/$bin"
  chmod +x "/usr/local/bin/$bin"
done
# CNI plugins
CNI_VERSION="${CNI_VERSION:-v1.6.2}"
mkdir -p /opt/cni/bin
curl -fsSL "https://github.com/containernetworking/plugins/releases/download/${CNI_VERSION}/cni-plugins-linux-amd64-${CNI_VERSION}.tgz" |
  tar -C /opt/cni/bin -xz
# crictl
CRICTL_VERSION="${CRICTL_VERSION:-v1.31.1}"
curl -fsSL "https://github.com/kubernetes-sigs/cri-tools/releases/download/${CRICTL_VERSION}/crictl-${CRICTL_VERSION}-linux-amd64.tar.gz" |
  tar -C /usr/local/bin -xz

cat >/etc/systemd/system/kubelet.service <<'EOF'
[Unit]
Description=kubelet: The Kubernetes Node Agent
Documentation=https://kubernetes.io/docs/reference/command-line-tools-reference/kubelet/
Wants=network-online.target
After=network-online.target

[Service]
ExecStart=/usr/local/bin/kubelet
Restart=always
StartLimitInterval=0
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
mkdir -p /etc/systemd/system/kubelet.service.d
cat >/etc/systemd/system/kubelet.service.d/10-kubeadm.conf <<'EOF'
[Service]
Environment="KUBELET_KUBECONFIG_ARGS=--bootstrap-kubeconfig=/etc/kubernetes/bootstrap-kubelet.conf --kubeconfig=/etc/kubernetes/kubelet.conf"
Environment="KUBELET_CONFIG_ARGS=--config=/var/lib/kubelet/config.yaml"
EnvironmentFile=-/var/lib/kubelet/kubeadm-flags.env
EnvironmentFile=-/etc/default/kubelet
ExecStart=
ExecStart=/usr/local/bin/kubelet $KUBELET_KUBECONFIG_ARGS $KUBELET_CONFIG_ARGS $KUBELET_KUBEADM_ARGS $KUBELET_EXTRA_ARGS
EOF
systemctl daemon-reload
systemctl enable --now kubelet

# Helm 3
if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi

echo "Node bootstrap complete on $(hostname -f)"
echo "kubeadm=$(kubeadm version -o short) kubectl=$(kubectl version --client -o yaml | awk '/gitVersion:/ {print $2; exit}')"
echo "KVM=$(test -c /dev/kvm && echo yes || echo no) TUN=$(test -c /dev/net/tun && echo yes || echo no)"
df -Th "$FSB_MOUNT" || true
