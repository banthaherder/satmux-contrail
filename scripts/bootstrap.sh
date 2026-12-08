#!/usr/bin/env bash
# First-boot setup for the satmux relay. Lightsail user data runs this as root.
# Inputs (environment): SATMUX_REPO, SATMUX_REF, SATMUX_PORT, SATMUX_HOST_KEY_B64 (the
# per-session SSH host key that the laptop already trusts). The PSK is not here: it is
# installed later over SSH by configure-server.sh.
# Result: /var/lib/satmux-bootstrap/status is "ok" or "failed: <reason>".
#         /var/lib/satmux-bootstrap/bbr is "active" or "unavailable: <reason>".
set -euo pipefail

STATE_DIR=/var/lib/satmux-bootstrap
STATUS="$STATE_DIR/status"
mkdir -p "$STATE_DIR"
echo running > "$STATUS"
trap 'echo "failed: line $LINENO: $BASH_COMMAND" > "$STATUS"' ERR

: "${SATMUX_REPO:?}" "${SATMUX_REF:?}" "${SATMUX_PORT:?}" "${SATMUX_HOST_KEY_B64:?}"
[[ "$SATMUX_REF" =~ ^[0-9a-f]{40}$ ]]
[[ "$SATMUX_PORT" =~ ^[0-9]+$ ]]
[ "$(id -u)" -eq 0 ]
echo "satmux bootstrap: ref=$SATMUX_REF port=$SATMUX_PORT"

# 0. Install the per-session SSH host key first, so the laptop can verify this host on its
#    first SSH connection (StrictHostKeyChecking=yes, no trust-on-first-use).
umask 077
printf '%s' "$SATMUX_HOST_KEY_B64" | base64 -d > /etc/ssh/ssh_host_ed25519_key.new
ssh-keygen -y -f /etc/ssh/ssh_host_ed25519_key.new > /etc/ssh/ssh_host_ed25519_key.pub.new
chmod 0600 /etc/ssh/ssh_host_ed25519_key.new
chmod 0644 /etc/ssh/ssh_host_ed25519_key.pub.new
mv -f /etc/ssh/ssh_host_ed25519_key.new /etc/ssh/ssh_host_ed25519_key
mv -f /etc/ssh/ssh_host_ed25519_key.pub.new /etc/ssh/ssh_host_ed25519_key.pub
unset SATMUX_HOST_KEY_B64
umask 022
systemctl try-restart ssh.service || true
echo "SSH host key: $(ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub)"

# 1. Packages. The Ubuntu image already has most of these; install only what is missing.
#    First boot can hold the dpkg lock (unattended-upgrades), so wait for it.
need=()
command -v python3 >/dev/null || need+=(python3)
command -v git >/dev/null || need+=(git)
command -v ss >/dev/null || need+=(iproute2)
command -v modprobe >/dev/null || need+=(kmod)
[ -f /etc/ssl/certs/ca-certificates.crt ] || need+=(ca-certificates)
if [ "${#need[@]}" -gt 0 ]; then
  export DEBIAN_FRONTEND=noninteractive
  for i in 1 2 3 4 5; do
    apt-get -o DPkg::Lock::Timeout=300 update -q && \
      apt-get -o DPkg::Lock::Timeout=300 install -y -q --no-install-recommends "${need[@]}" && break
    echo "apt attempt $i failed; retry in 15 s"; sleep 15
  done
fi
python3 -c 'import sys; assert sys.version_info >= (3, 9), sys.version'

# 2. Dedicated unprivileged system user.
id satmux >/dev/null 2>&1 || \
  useradd --system --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin satmux

# 3 + 4. Upstream checkout at the pinned commit. Root owns it; the service only reads it.
if [ ! -d /opt/satmux/.git ]; then
  for i in 1 2 3 4 5; do
    rm -rf /opt/satmux
    git clone --quiet "$SATMUX_REPO" /opt/satmux && break
    echo "git clone attempt $i failed; retry in 10 s"; sleep 10
  done
fi
git -C /opt/satmux cat-file -e "${SATMUX_REF}^{commit}" 2>/dev/null || \
  git -C /opt/satmux fetch --quiet origin "$SATMUX_REF"
git -C /opt/satmux -c advice.detachedHead=false checkout --quiet --detach "$SATMUX_REF"
[ "$(git -C /opt/satmux rev-parse HEAD)" = "$SATMUX_REF" ]
chown -R root:root /opt/satmux
chmod -R go-w /opt/satmux

# 5. BBR. The upstream server also asks for bbr per socket (TCP_CONGESTION) and sets
#    MSS 1280, 2 MiB socket buffers and keepalive. We set the system default to bbr, which
#    also allows unprivileged sockets to select it, and raise the buffer maxima so the
#    upstream 2 MiB requests are not capped at the 208 KiB kernel default.
bbr="unavailable: unknown"
modprobe tcp_bbr 2>/dev/null || true
echo tcp_bbr > /etc/modules-load.d/satmux-bbr.conf
cat > /etc/sysctl.d/99-satmux.conf <<'EOF'
# satmux relay (written by satmux-contrail bootstrap.sh)
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
net.core.rmem_max=4194304
net.core.wmem_max=4194304
EOF
if [ "$SATMUX_PORT" -lt 1024 ]; then
  # A port below 1024 (for example 443): let the unprivileged satmux user bind it.
  echo "net.ipv4.ip_unprivileged_port_start=$SATMUX_PORT" >> /etc/sysctl.d/99-satmux.conf
  sysctl -q -w "net.ipv4.ip_unprivileged_port_start=$SATMUX_PORT"
fi
if grep -qw bbr /proc/sys/net/ipv4/tcp_available_congestion_control; then
  sysctl -q -p /etc/sysctl.d/99-satmux.conf
  if [ "$(sysctl -n net.ipv4.tcp_congestion_control)" = bbr ]; then
    bbr=active
  else
    bbr="unavailable: sysctl did not take effect"
  fi
else
  bbr="unavailable: kernel has no tcp_bbr ($(cat /proc/sys/net/ipv4/tcp_available_congestion_control))"
fi
echo "$bbr" > "$STATE_DIR/bbr"
echo "BBR: $bbr"

# 6. Service settings and unit. The unit starts only when /etc/satmux/server.env exists.
install -d -m 0755 /etc/satmux
printf 'SATMUX_PORT=%s\n' "$SATMUX_PORT" > /etc/satmux/settings.env
chmod 0644 /etc/satmux/settings.env
install -m 0644 "$STATE_DIR/satmux.service" /etc/systemd/system/satmux.service
systemctl daemon-reload
systemctl enable satmux.service

echo ok > "$STATUS"
echo "satmux bootstrap: done"
