#!/bin/bash
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Root erforderlich"; exit 1; }
[[ $# -eq 1 ]] || exit 2
case "$1" in 90|180|365|730) days="$1";; *) exit 2;; esac
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
exec 9>/run/lock/smartterminal-tls.lock
flock -n 9 || { echo "Erneuerung läuft bereits"; exit 1; }
dir=/etc/nginx/smartterminal-tls
trust=/etc/smartterminal/central-local.crt
for f in "$dir/server.crt" "$dir/server.key" "$trust"; do
    [[ -f "$f" && ! -L "$f" ]] || exit 1
done
# Restrict this first implementation to the known local installation.
ip=10.0.0.48
ip -4 -o addr show | grep -F " $ip/" >/dev/null
openssl x509 -in "$dir/server.crt" -noout -checkip "$ip" | grep -F 'does match' >/dev/null
nginx -t
backup=$(mktemp -d /etc/nginx/smartterminal-tls-backup.XXXXXXXX)
cp -a "$dir/server.crt" "$dir/server.key" "$trust" "$backup/"
stage=$(mktemp -d "$dir/.renew.XXXXXXXX")
changed=0
cleanup() {
    rc=$?
    trap - EXIT
    if [[ $rc -ne 0 && $changed -eq 1 ]]; then
        cp -a "$backup/server.crt" "$dir/server.crt"
        cp -a "$backup/server.key" "$dir/server.key"
        cp -a "$backup/central-local.crt" "$trust"
        if nginx -t && systemctl reload nginx; then
            logger -t smartterminal-tls "Renewal failed; previous files restored"
        else
            echo "Rollback reload failed; inspect Nginx immediately" >&2
        fi
    fi
    rm -rf -- "$stage"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days "$days" \
    -subj "/CN=$ip" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:$ip" \
    -addext "extendedKeyUsage=serverAuth" -keyout "$stage/server.key" -out "$stage/server.crt"
changed=1
install -m 600 -o root -g root "$stage/server.key" "$dir/server.key"
install -m 644 -o root -g root "$stage/server.crt" "$dir/server.crt"
install -m 644 -o root -g smartterminal "$stage/server.crt" "$trust"
nginx -t
systemctl reload nginx
for attempt in {1..10}; do
    if runuser -u smartterminal -- curl --max-time 3 --cacert "$trust" -fsS https://127.0.0.1:8443/health >/dev/null &&
       runuser -u smartterminal -- curl --max-time 3 --cacert "$trust" -fsS "https://$ip:8443/health" >/dev/null &&
       [[ $(runuser -u smartterminal -- curl --max-time 3 --cacert "$trust" -sS -o /dev/null -w "%{http_code}" "https://$ip:8444/") == 401 ]] &&
       runuser -u smartterminal -- curl --max-time 3 --cacert "$trust" -fsS "https://$ip:8445/" >/dev/null; then
        logger -t smartterminal-tls "Local TLS renewed for $days days; backup $backup"
        echo "Zertifikat erneuert. Sicherung: $backup"
        exit 0
    fi
    sleep 1
done
exit 1
