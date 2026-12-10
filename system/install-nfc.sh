#!/bin/bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo"; exit 1; }
cd "$(dirname "$(readlink -f "$0")")/.."
[[ "$(pwd)" == /opt/OpenClockwork-SmartTerminal ]] || { echo "Unexpected installation path"; exit 1; }
id smartterminal >/dev/null
test -x .venv/bin/python
apt-get update
apt-get install -y pcscd pcsc-tools libccid libpcsclite-dev swig python3-dev build-essential polkitd
.venv/bin/python -m pip install 'pyscard==2.3.2'
install -d -o root -g root -m 0755 /usr/local/lib/smartterminal
install -o root -g root -m 0755 system/smartterminal-system.py /usr/local/lib/smartterminal/smartterminal-system.py
# Preserve existing units and local overrides.
if [[ ! -e /etc/systemd/system/smartterminal-nfc.service ]]; then
cat >/etc/systemd/system/smartterminal-nfc.service <<'EOF'
[Unit]
Description=OpenClockwork SmartTerminal NFC
After=pcscd.socket
Wants=pcscd.socket
[Service]
Type=simple
User=smartterminal
Group=smartterminal
WorkingDirectory=/opt/OpenClockwork-SmartTerminal
ExecStart=/opt/OpenClockwork-SmartTerminal/.venv/bin/python -m app.plugins.nfc_daemon
RuntimeDirectory=smartterminal-nfc
RuntimeDirectoryMode=0750
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
UMask=0027
[Install]
WantedBy=multi-user.target
EOF
fi
if [[ ! -e /etc/systemd/system/smartterminal-system.socket ]]; then
cat >/etc/systemd/system/smartterminal-system.socket <<'EOF'
[Unit]
Description=SmartTerminal System Helper Socket
[Socket]
ListenStream=/run/smartterminal-system.sock
SocketUser=root
SocketGroup=smartterminal
SocketMode=0660
Accept=yes
MaxConnections=4
RemoveOnStop=yes
[Install]
WantedBy=sockets.target
EOF
fi
if [[ ! -e /etc/systemd/system/smartterminal-system@.service ]]; then
cat >/etc/systemd/system/smartterminal-system@.service <<'EOF'
[Unit]
Description=SmartTerminal System Helper
[Service]
Type=oneshot
User=root
Group=root
ExecStart=/usr/bin/python3 -I /usr/local/lib/smartterminal/smartterminal-system.py
StandardInput=socket
StandardOutput=socket
StandardError=journal
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
TimeoutStartSec=25
EOF
fi
install -d -m 0755 /etc/polkit-1/rules.d
cat >/etc/polkit-1/rules.d/50-smartterminal-nfc.rules <<'EOF'
polkit.addRule(function(action, subject) {
    if (subject.user == "smartterminal" &&
        action.id == "org.freedesktop.systemd1.manage-units" &&
        action.lookup("unit") == "smartterminal-nfc.service" &&
        ["start", "stop", "restart"].indexOf(action.lookup("verb")) >= 0)
        return polkit.Result.YES;
    if (subject.user == "smartterminal" &&
        ["org.debian.pcsc-lite.access_card", "org.debian.pcsc-lite.access_pcsc"].indexOf(action.id) >= 0)
        return polkit.Result.YES;
});
EOF
systemctl daemon-reload
systemctl enable --now pcscd.socket smartterminal-system.socket
systemctl restart polkit
# Do not change an existing NFC activation or autostart preference.
if [[ "${1:-}" == "--enable-nfc" ]]; then
    systemctl enable --now smartterminal-nfc.service
fi
systemctl status smartterminal-system.socket --no-pager
echo "NFC installer finished. Restart administration to load updated code."
