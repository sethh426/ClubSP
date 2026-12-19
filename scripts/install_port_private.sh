#!/usr/bin/env bash
# First installation only. Run from a checked-out, reviewed, green CI commit
# on the intended Ubuntu VPS. Does not touch Nginx, DNS, firewall or public PORT.
set -euo pipefail
umask 077
if [[ $EUID -ne 0 ]]; then
  echo "Run this reviewed installer as root on the intended VPS (sudo bash scripts/install_port_private.sh)." >&2
  exit 1
fi
if [[ ! -t 0 || ! -t 1 ]]; then
  echo "An interactive terminal is required for owner password and enrollment setup." >&2
  exit 1
fi
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
commit="$(git -c safe.directory="$repo" -C "$repo" rev-parse HEAD)"
release="/opt/port-intelligence/releases/$commit"
state="/var/lib/port-intelligence"
config="/etc/port-intelligence"
if [[ -e /etc/systemd/system/port-intelligence.service || -e /opt/port-intelligence/current || -e "$state" || -e "$release" || -e "$config" ]]; then
  echo "A PORT installation already exists or a previous attempt was incomplete; stop and inspect it instead of overwriting data." >&2
  exit 1
fi
if id portintel >/dev/null 2>&1; then
  echo "The portintel user already exists. Inspect it before retrying." >&2
  exit 1
fi
if ! command -v python3 || ! command -v git || ! command -v systemctl || ! command -v curl; then
  echo "Install Python 3 (with python3-venv), git, curl and systemd first." >&2
  exit 1
fi
python3 -c 'import sys; assert sys.version_info >= (3, 11)'
echo "Installing reviewed commit $commit as a loopback-only service; no public ingress will be enabled."
read -rp "Type INSTALL to proceed: " answer
[[ "$answer" == "INSTALL" ]] || exit 1
# Release is fixed to the commit, not uncommitted files, and not writable by the service.
install -d -m 0755 /opt/port-intelligence/releases "$release"
git -c safe.directory="$repo" -C "$repo" archive "$commit" | tar -x -C "$release"
chmod -R a+rX,go-w "$release"
python3 -m venv "$release/.venv"
"$release/.venv/bin/python" -m pip install "$release[port]"
chmod -R a+rX,go-w "$release"
useradd --system --user-group --no-create-home --home-dir "$state" --shell /usr/sbin/nologin portintel
install -d -o portintel -g portintel -m 0700 "$state" "$state/auth"
install -d -m 0700 "$config"
cat > "$config/port.env" <<'ENV'
CLUBSP_ENV=production
PORT_AUTH_DIRECTORY=/var/lib/port-intelligence/auth
GOOGLE_MAILBOX_EMAIL=nationwideport@gmail.com
GOOGLE_REDIRECT_URI=https://admin.nationwideport.com/auth/gmail/callback
ENV
chmod 0600 "$config/port.env"
# No password or bootstrap token is passed on the command line or committed.
runuser -u portintel -- "$release/.venv/bin/python" -m app.port_auth --directory "$state/auth" --origin https://admin.nationwideport.com
ln -s "$release" /opt/port-intelligence/current
install -m 0644 "$release/deploy/port-intelligence.service" /etc/systemd/system/port-intelligence.service
systemctl daemon-reload
systemctl enable --now port-intelligence.service
# Host check accepts only configured HTTPS Host even through loopback.
for _ in {1..20}; do
  if curl --silent --fail -H 'Host: admin.nationwideport.com' http://127.0.0.1:8765/api/health >/dev/null; then
    echo "Private loopback service is responding. No public admin route was created."
    exit 0
  fi
  sleep 1
done
echo "Service did not pass its loopback health check. Inspect sudo journalctl -u port-intelligence.service -n 60 --no-pager" >&2
exit 1
