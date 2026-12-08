#!/usr/bin/env bash
# Install the satmux PSK and start the service. satmuxctl runs this as root over SSH.
# The PSK arrives on stdin (one line, 64 hex characters), so it never appears in argv,
# Terraform state or user data. Output: key=value lines for satmuxctl.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "error=run as root" >&2; exit 2; }
status="$(cat /var/lib/satmux-bootstrap/status 2>/dev/null || echo missing)"
[ "$status" = ok ] || { echo "error=bootstrap status is '$status'" >&2; exit 3; }

IFS= read -r PSK || true
[[ "$PSK" =~ ^[0-9a-f]{64}$ ]] || { echo "error=PSK on stdin must be 64 lowercase hex characters" >&2; exit 4; }

# shellcheck disable=SC1091
. /etc/satmux/settings.env
PORT="${SATMUX_PORT:?}"

umask 077
tmp="$(mktemp /etc/satmux/.server.env.XXXXXX)"
printf 'SATMUX_PSK=%s\n' "$PSK" > "$tmp"
chown root:root "$tmp"
chmod 0600 "$tmp"
mv -f "$tmp" /etc/satmux/server.env
unset PSK

systemctl restart satmux.service

listening=no
for _ in $(seq 1 40); do
  if ss -Hltn "sport = :$PORT" | grep -q .; then listening=yes; break; fi
  sleep 0.5
done

echo "service=$(systemctl is-active satmux.service || true)"
echo "listening=$listening"
echo "listen_addr=$(ss -Hltn "sport = :$PORT" | awk '{print $4}' | paste -sd, -)"
echo "env_file_mode=$(stat -c '%a %U:%G' /etc/satmux/server.env)"
echo "bbr=$(cat /var/lib/satmux-bootstrap/bbr 2>/dev/null || echo unknown)"
echo "tcp_congestion_control=$(sysctl -n net.ipv4.tcp_congestion_control)"
echo "tcp_available_congestion_control=$(sysctl -n net.ipv4.tcp_available_congestion_control | tr ' ' ',')"
echo "default_qdisc=$(sysctl -n net.core.default_qdisc)"
echo "satmux_ref=$(git -C /opt/satmux rev-parse HEAD)"
echo "python=$(python3 -c 'import platform; print(platform.python_version())')"

[ "$listening" = yes ] || { journalctl -u satmux.service --no-pager -n 30 >&2; exit 5; }
