#!/bin/bash
set -euo pipefail
umask 027
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
ROOT=/opt/OpenClockwork-SmartTerminal
[[ -f "$ROOT/app/central_api.py" ]] || { echo "Clone repository to $ROOT first"; exit 1; }
# Service code must not be writable by the service account.
apt-get update
apt-get install -y python3 python3-venv curl
id smartterminal-central >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/smartterminal-central --shell /usr/sbin/nologin smartterminal-central
install -d -o root -g root -m 0755 /opt/smartterminal-central
install -d -o root -g smartterminal-central -m 0750 /etc/smartterminal-central
install -d -o smartterminal-central -g smartterminal-central -m 0700 /var/lib/smartterminal-central
install -d -o root -g root -m 0755 /opt/smartterminal-central/app/plugins
for f in central_api.py central_registry.py central_ui.py; do
    install -o root -g root -m 0644 "$ROOT/app/$f" "/opt/smartterminal-central/app/$f"
done
install -o root -g root -m 0644 "$ROOT/app/plugins/cards.py" /opt/smartterminal-central/app/plugins/cards.py
python3 -m venv /opt/smartterminal-central/.venv
/opt/smartterminal-central/.venv/bin/python -m pip install 'fastapi>=0.115,<1' 'uvicorn>=0.30,<1'
# Allow the service account to read and execute root-owned application code.
# Also repair permissions from earlier installations; keep secrets outside this tree.
chgrp -R smartterminal-central /opt/smartterminal-central
chmod -R g+rX /opt/smartterminal-central
runuser -u smartterminal-central -- /opt/smartterminal-central/.venv/bin/python -c 'import fastapi, uvicorn'

TOKEN=/etc/smartterminal-central/admin.token
if [[ ! -e "$TOKEN" ]]; then
    python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > "$TOKEN"
fi
chown root:smartterminal-central "$TOKEN"
chmod 0640 "$TOKEN"
cat > /etc/systemd/system/smartterminal-central.service <<'EOF'
[Unit]
Description=SmartTerminal Central Registry
After=network.target

[Service]
User=smartterminal-central
Group=smartterminal-central
WorkingDirectory=/opt/smartterminal-central
Environment=SMARTTERMINAL_CENTRAL_TOKEN_FILE=/etc/smartterminal-central/admin.token
Environment=SMARTTERMINAL_CENTRAL_DB=/var/lib/smartterminal-central/central.sqlite3
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/smartterminal-central/.venv/bin/python -m uvicorn app.central_api:factory --factory --host 127.0.0.1 --port 8770 --no-proxy-headers
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ReadWritePaths=/var/lib/smartterminal-central

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable smartterminal-central.service
systemctl restart smartterminal-central.service
for i in {1..20}; do
    if curl -fsS http://127.0.0.1:8770/health; then
        echo
        echo "Central service ready on loopback port 8770."
        exit 0
    fi
    sleep 1
done
journalctl -u smartterminal-central.service -n 30 --no-pager
exit 1
