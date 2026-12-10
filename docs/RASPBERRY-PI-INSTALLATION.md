# Installation auf dem Raspberry Pi

Diese Anleitung beschreibt die native Installation ohne Docker auf Raspberry Pi OS 64 Bit (Debian 13 / Trixie), mit Feitian 502-CL NFC-Leser, lokaler Stempeloberfläche und Webadministration. Die Installation, Serverkopplung und NFC-Diagnose wurden auf ARM64 durchgeführt; Kiosk-Autostart und produktive Buchung sind separat zu testen.

## 1. Voraussetzungen

- Raspberry Pi mit Raspberry Pi OS 64 Bit Desktop, Netzwerk und optional Touchscreen.
- SSH-Zugang und Benutzer mit sudo-Rechten (Beispiele: `pi`).
- Zentraler OpenClockwork-Server, eigenes Terminal und einmaliger Kopplungscode.
- Optional USB-PC/SC-Kartenleser (getestet: Feitian 502-CL, USB-ID 096e:0608).

Alle Befehle auf dem Raspberry ausführen. IP-Adressen und Benutzernamen anpassen. Für produktive Installationen HTTPS verwenden; unverschlüsseltes HTTP nur in einem isolierten, vertrauenswürdigen Testnetz.

## 2. System vorbereiten

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y git python3 python3-pip python3-venv python3-pyscard pcscd pcsc-tools libccid curl openssl chromium
sudo systemctl enable --now pcscd.socket
lsusb
sudo pcsc_scan
```

Karte auflegen und entfernen. ATR und Kartenstatus müssen erscheinen. Mit Strg+C beenden.

## 3. Dienstbenutzer und PC/SC-Berechtigungen

```bash
id smartterminal >/dev/null 2>&1 || sudo useradd --system --user-group --home-dir /var/lib/smartterminal --shell /usr/sbin/nologin smartterminal
sudo install -d -m 750 -o root -g smartterminal /etc/smartterminal
sudo install -d -m 750 -o smartterminal -g smartterminal /var/lib/smartterminal
sudo tee /etc/polkit-1/rules.d/49-smartterminal-pcsc.rules >/dev/null <<'EOF'
polkit.addRule(function(action, subject) {
    if ((action.id == "org.debian.pcsc-lite.access_pcsc" ||
         action.id == "org.debian.pcsc-lite.access_card") &&
        (subject.user == "pi" || subject.user == "smartterminal")) {
        return polkit.Result.YES;
    }
});
EOF
sudo systemctl restart polkit
sudo systemctl restart pcscd
pcsc_scan
```

Die Regel behebt insbesondere „SCardEstablishContext: Access denied“ in SSH-Sitzungen. Bei anderem Desktop-Benutzer `pi` ersetzen oder den interaktiven Benutzer aus der Regel entfernen.

## 4. Software installieren

```bash
cd /opt
sudo git clone https://github.com/Markus4771/OpenClockwork-SmartTerminal.git
cd OpenClockwork-SmartTerminal
sudo python3 -m venv --system-site-packages .venv
sudo .venv/bin/pip install -r requirements.txt -r requirements-kiosk.txt
sudo -u smartterminal .venv/bin/python -c "from smartcard.System import readers; print(readers())"
sudo install -m 644 systemd/smartterminal.service /etc/systemd/system/
sudo install -m 644 systemd/smartterminal-admin.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now smartterminal.service
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/
```

Erwartet: HTTP 200. HEAD-Anfragen (`curl -I`) können HTTP 405 liefern. Das Repository bleibt root-eigen; Git-Befehle daher mit sudo ausführen. Der Stempeldienst startet zunächst im Demo-Modus.

## 5. Administration einrichten

```bash
sudo sh -c 'umask 027; if [ ! -e /etc/smartterminal/admin.password ]; then openssl rand -hex 24 > /etc/smartterminal/admin.password; fi'
sudo chown root:smartterminal /etc/smartterminal/admin.password
sudo chmod 640 /etc/smartterminal/admin.password
sudo tee /etc/smartterminal/admin.env >/dev/null <<'EOF'
SMARTTERMINAL_MODE=demo
SMARTTERMINAL_WEB_PAIR=0
EOF
sudo chown root:smartterminal /etc/smartterminal/admin.env
sudo chmod 640 /etc/smartterminal/admin.env
sudo systemctl enable --now smartterminal-admin
sudo systemctl status smartterminal-admin --no-pager
```

Lokal: http://127.0.0.1:8766, Benutzer `admin`. Passwort lokal mit `sudo cat /etc/smartterminal/admin.password` anzeigen; nicht veröffentlichen. Empfohlener Fernzugriff per SSH-Tunnel:

```bash
ssh -N -L 8766:127.0.0.1:8766 pi@SmartTerminal
```

Danach http://localhost:8766 am Verwaltungs-PC öffnen.

### Optional: direkter LAN-Zugriff (nur isoliertes Verwaltungsnetz)

Die Administration verwendet HTTP Basic Auth; ohne TLS sind Anmeldedaten im Netz nicht verschlüsselt. Keine Internet-Portfreigabe. Zugriff per Firewall auf berechtigte Verwaltungsrechner begrenzen. Die Stempeloberfläche bleibt auf Loopback.

```bash
hostname -I
sudo nano /etc/smartterminal/admin.env
```

Zusätzlich zu den vorhandenen Variablen eintragen (Beispiel-IP ersetzen):

```ini
SMARTTERMINAL_LAN_HTTP=1
SMARTTERMINAL_LAN_HOST=192.168.10.48
```

```bash
sudo mkdir -p /etc/systemd/system/smartterminal-admin.service.d
sudo tee /etc/systemd/system/smartterminal-admin.service.d/override.conf >/dev/null <<'EOF'
[Service]
ExecStart=
ExecStart=/opt/OpenClockwork-SmartTerminal/.venv/bin/uvicorn app.admin:app --host 0.0.0.0 --port 8766 --no-access-log
EOF
sudo systemctl daemon-reload
sudo systemctl restart smartterminal-admin
sudo ss -lntp | grep 8766
```

Aufruf: http://<Raspberry-IP>:8766 (die tatsächliche IP einsetzen). Der Host muss mit SMARTTERMINAL_LAN_HOST übereinstimmen. Eine feste IP oder DHCP-Reservierung ist sinnvoll.

## 6. NFC-Diagnose

Administration → Plugins → NFC/PCSC → Lesegeräte suchen → Leser auswählen → Kartentest starten. Karte innerhalb von 15 Sekunden auflegen und wieder entfernen. Erwartet: Karte erkannt, ATR angezeigt, Kartenentfernung erkannt. Ein YubiKey 5 NFC wurde erfolgreich erkannt. ATR ist keine eindeutige Mitarbeiter-ID; dieser Test führt keine Authentifizierung oder Buchung durch.

## 7. Serverkopplung und Live-Modus

Im zentralen OpenClockwork ein separates Terminal für den Raspberry erstellen und einen Kopplungscode generieren. Eine bestehende Kopplung nicht versehentlich überschreiben. Beispiel mit HTTPS; URL durch die tatsächliche Serveradresse ersetzen.

```bash
SERVER=https://clock.example.org
curl -fsS "$SERVER/api/health"
cd /opt/OpenClockwork-SmartTerminal
sudo -u smartterminal .venv/bin/python -m app.pair "$SERVER" --name Raspberry --token-file /var/lib/smartterminal/device.token
```

Code interaktiv eingeben. Erwartet: gekoppelt, PIN verfügbar, kein Standort erforderlich für diesen Kiosk. Bei bereits vorhandener Token-Datei nicht blind erneut koppeln; Status und serverseitige Registrierung prüfen.

```bash
sudo tee /etc/smartterminal/config.json >/dev/null <<EOF
{
  "mode": "live",
  "url": "$SERVER",
  "token_file": "/var/lib/smartterminal/device.token",
  "allow_http": false
}
EOF
sudo chown root:smartterminal /etc/smartterminal/config.json
sudo chmod 640 /etc/smartterminal/config.json
sudo mkdir -p /etc/systemd/system/smartterminal.service.d
sudo tee /etc/systemd/system/smartterminal.service.d/override.conf >/dev/null <<'EOF'
[Unit]
Description=OpenClockwork SmartTerminal (Live)
[Service]
UnsetEnvironment=SMARTTERMINAL_MODE
Environment=SMARTTERMINAL_CONFIG_FILE=/etc/smartterminal/config.json
EOF
sudo sed -i '/^SMARTTERMINAL_MODE=/d; /^SMARTTERMINAL_CONFIG_FILE=/d' /etc/smartterminal/admin.env
echo 'SMARTTERMINAL_CONFIG_FILE=/etc/smartterminal/config.json' | sudo tee -a /etc/smartterminal/admin.env >/dev/null
sudo chown root:smartterminal /etc/smartterminal/admin.env
sudo chmod 640 /etc/smartterminal/admin.env
sudo systemctl daemon-reload
sudo systemctl restart smartterminal smartterminal-admin
```

Für einen ausdrücklich isolierten HTTP-Testserver stattdessen SERVER mit http:// setzen, beim Kopplungsbefehl `--allow-http` ergänzen und in config.json `"allow_http": true` setzen. Token und Mitarbeiter-PIN werden bei HTTP unverschlüsselt übertragen.

Web-Neukopplung bleibt standardmäßig deaktiviert. Falls ausdrücklich benötigt, SMARTTERMINAL_WEB_PAIR=1 in admin.env setzen und in einem zusätzlichen systemd-Drop-in für den Administrationsdienst unter [Service] `ReadWritePaths=/var/lib/smartterminal` ergänzen. Nur über einen geschützten Verwaltungszugang verwenden.

In der Administration muss nun „live“, „Verbunden“, der Terminalname und „PIN verfügbar: Ja“ stehen. Mit einem dafür vorgesehenen Testmitarbeiter eine Buchung durchführen und serverseitig kontrollieren. Live-Buchungen sind echte Arbeitszeitbuchungen.

## 8. Kiosk-Modus (Labwc / Wayland)

Raspberry Pi OS Desktop: mit `sudo raspi-config` Desktop Autologin aktivieren und Screen Blanking deaktivieren. Prüfen, ob Labwc die aktive grafische Sitzung ist. Die folgenden Befehle als Desktop-Benutzer (nicht root) ausführen:

```bash
mkdir -p ~/.config/labwc ~/.local/bin
cat > ~/.local/bin/smartterminal-kiosk.sh <<'EOF'
#!/bin/bash
until curl -fsS http://127.0.0.1:8765/ >/dev/null; do
    sleep 2
done
while true; do
    chromium --kiosk --no-first-run --noerrdialogs \
        --user-data-dir="$HOME/.config/smartterminal-chromium" \
        http://127.0.0.1:8765/
    sleep 3
done
EOF
chmod +x ~/.local/bin/smartterminal-kiosk.sh
# Systemweiten Autostart als Vorlage erhalten, falls noch keine Benutzerdatei existiert.
if [ ! -e ~/.config/labwc/autostart ] && [ -f /etc/xdg/labwc/autostart ]; then
    cp /etc/xdg/labwc/autostart ~/.config/labwc/autostart
fi
LINE="$HOME/.local/bin/smartterminal-kiosk.sh &"
grep -qxF "$LINE" ~/.config/labwc/autostart 2>/dev/null || printf '%s\n' "$LINE" >> ~/.config/labwc/autostart
sudo reboot
```

Nach Neustart Vollbild, Touch-Eingabe und dauerhafte Anzeige testen. Autologin und Kiosk sind keine vollständige Betriebssystem-Sperre; physische Anschlüsse und Desktop-Zugriff bei öffentlich zugänglichen Geräten absichern. Bei anderer Desktop-Sitzung den entsprechenden Autostart-Mechanismus verwenden.


### Fehlerbehebung: weißer Bildschirm nach dem Neustart

Wenn der Bildschirm nach dem automatischen Chromium-Start weiß bleibt, zunächst per SSH prüfen:

```bash
sudo systemctl status smartterminal --no-pager -l
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/
ps -eo user,pid,args | grep -E 'chromium|labwc|smartterminal-kiosk' | grep -v grep
loginctl list-sessions
```

Im beobachteten Fehlerfall liefen der SmartTerminal-Dienst, Labwc, das Kiosk-Skript und Chromium; der lokale Webserver antwortete mit HTTP 200. Chromium verwendete Wayland und GPU-Rasterisierung. Ein Grafikproblem ist daher eine mögliche, aber noch nicht bestätigte Ursache.

Als Desktop-Benutzer (ohne sudo) das bisherige Skript sichern und testweise die GPU-Beschleunigung deaktivieren:

```bash
cp ~/.local/bin/smartterminal-kiosk.sh ~/.local/bin/smartterminal-kiosk.sh.bak
cat > ~/.local/bin/smartterminal-kiosk.sh <<'EOF'
#!/bin/bash

until curl -fsS http://127.0.0.1:8765/ >/dev/null; do
    sleep 2
done

sleep 5

while true; do
    chromium \
        --kiosk \
        --no-first-run \
        --noerrdialogs \
        --disable-gpu \
        --disable-gpu-rasterization \
        --disable-session-crashed-bubble \
        --ozone-platform=wayland \
        --user-data-dir="$HOME/.config/smartterminal-chromium" \
        http://127.0.0.1:8765/ \
        >> "$HOME/smartterminal-kiosk.log" 2>&1
    sleep 3
done
EOF
chmod +x ~/.local/bin/smartterminal-kiosk.sh
sudo reboot
```

Nach dem Neustart die Anzeige prüfen. Falls sie weiterhin weiß bleibt:

```bash
tail -80 ~/smartterminal-kiosk.log
sudo journalctl -u smartterminal -b --no-pager
journalctl --user -b --no-pager | grep -Ei 'chromium|labwc|error|wayland' | tail -60
```

HTTP 200 allein bestätigt nicht, dass die Benutzeroberfläche vollständig gerendert wird. Gegebenenfalls müssen anschließend Browser- und JavaScript-Fehler untersucht werden. Die Serverkopplung, NFC-Konfiguration und Geräteschlüssel bleiben unverändert.

Die Änderung ist reversibel:

```bash
cp ~/.local/bin/smartterminal-kiosk.sh.bak ~/.local/bin/smartterminal-kiosk.sh
chmod +x ~/.local/bin/smartterminal-kiosk.sh
sudo reboot
```

**Teststatus:** Der weiße Bildschirm wurde beobachtet; die Wirksamkeit der GPU-Deaktivierung wurde noch nicht bestätigt.

## 9. Wartung und Fehlerdiagnose

```bash
sudo systemctl status smartterminal smartterminal-admin --no-pager -l
sudo journalctl -u smartterminal -u smartterminal-admin -n 100 --no-pager
sudo journalctl -u pcscd -n 50 --no-pager
sudo ss -lntp | grep -E '8765|8766'
cd /opt/OpenClockwork-SmartTerminal
sudo git status
cat VERSION
```

Updates erst nach Sicherung der Konfiguration, geschützter Token-Datei und Administrationsdatenbank sowie Prüfung der Release-Hinweise durchführen. Git-Updates mit sudo, Abhängigkeiten in .venv aktualisieren und Dienste neu starten. Neue Dienstdateien nur nach Prüfung übernehmen; lokale Drop-ins erhalten.

## 10. Abnahme

- [ ] NFC-Leser auch als Dienstbenutzer erkannt.
- [ ] Administration erreichbar, Anmeldung erfolgreich.
- [ ] NFC-Karte und Entfernung im Diagnosetest erkannt.
- [ ] Serverkopplung und Live-Status bestätigt.
- [ ] PIN-Testbuchung serverseitig kontrolliert.
- [ ] Neustart und Kiosk-Autostart erfolgreich.
- [ ] Netzwerkzugriff beschränkt und Transportverschlüsselung geprüft.

Produktive RFID/NFC-Mitarbeiterauthentifizierung ist in der dokumentierten Version noch nicht durch den Diagnosetest abgedeckt. Kein automatischer Update-Dienst Bestandteil dieser Anleitung.
