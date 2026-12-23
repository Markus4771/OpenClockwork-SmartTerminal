"""Web application with explicit host allowlist; loopback by default."""
import os
import secrets
import html
import sqlite3
import hmac
import hashlib
import httpx
import tempfile
import asyncio
from urllib.parse import urlsplit, parse_qs
from fastapi.responses import RedirectResponse
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, JSONResponse
from app.openclockwork import OpenClockwork
from app.config import load_config
from app.plugin_manager import catalog, API_VERSION, PIN_VERSION, pin_self_test
from app.plugins.readers import SimulatorReader, HIDReader, pcsc_devices, pcsc_card_test, reader_id, self_test as reader_self_test, VERSION as READER_VERSION

config = load_config()

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
security = HTTPBasic()
password = Path(os.environ["SMARTTERMINAL_ADMIN_PASSWORD_FILE"]).read_text().strip()
if len(password) < 20:
    raise RuntimeError("Administrator password must contain at least 20 characters")

allowed_hosts = {"127.0.0.1:8766", "localhost:8766"}
if os.getenv("SMARTTERMINAL_LAN_HTTP") == "1":
    allowed_hosts.add(os.environ["SMARTTERMINAL_LAN_HOST"] + ":8766")

https_host = os.getenv("SMARTTERMINAL_HTTPS_HOST", "")
https_authority = https_host + ":8444" if https_host else None
if https_authority:
    allowed_hosts.add(https_authority)

@app.middleware("http")
async def protect(request: Request, call_next):
    if request.headers.get("host") not in allowed_hosts:
        return JSONResponse({"detail": "Invalid host"}, status_code=403)
    host = request.headers.get("host", "")
    expected_origin = ("https://" if host == https_authority else "http://") + host
    if request.method == "POST" and request.headers.get("origin") != expected_origin:
        return JSONResponse({"detail": "Invalid origin"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    return response

def authenticate(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username.encode(), b"admin")
    pass_ok = secrets.compare_digest(credentials.password.encode(), password.encode())
    if not (user_ok and pass_ok):
        raise HTTPException(401, "Anmeldung erforderlich", headers={"WWW-Authenticate": "Basic"})


DB = Path(os.getenv("SMARTTERMINAL_ADMIN_DB", "/var/lib/smartterminal-admin/settings.sqlite3"))
CSRF = hmac.new(password.encode(), b"smartterminal-admin-form-v1", hashlib.sha256).hexdigest()
MENU = {"": "Übersicht", "server": "Server", "terminal": "Terminal", "central": "Zentralverwaltung", "plugins": "Plugins", "network": "Netzwerk", "system": "System", "services": "Dienste", "updates": "Updates", "security": "Sicherheit", "logs": "Protokolle"}

def draft():
    with sqlite3.connect(DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        row = db.execute("SELECT value FROM settings WHERE key='server_draft'").fetchone()
        return row[0] if row else config.url

def page(section, body):
    nav = "".join(f'<a class="{"active" if key == section else ""}" href="/{key}">{html.escape(label)}</a>' for key,label in MENU.items())
    return '<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SmartTerminal Administration</title><style>body{font:16px system-ui;background:#f1f5f9;color:#172033;margin:0}header{background:#172033;color:white;padding:22px}nav{display:flex;flex-direction:column;gap:5px;padding:18px;background:#172033;position:fixed;top:66px;bottom:0;width:190px;overflow:auto}nav a{color:#e2e8f0;text-decoration:none;padding:10px;border-radius:6px}nav a.active{background:#34578a;color:white}main{max-width:1000px;margin:24px 24px 24px 250px;padding:24px;background:white;border-radius:12px}@media(max-width:700px){nav{position:static;width:auto;flex-direction:row;flex-wrap:wrap}main{margin:12px;padding:16px}}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:12px;border-bottom:1px solid #ddd}input{width:95%;padding:10px}button{padding:10px 16px;margin-top:12px;background:#2457a7;color:white;border:0;border-radius:6px;cursor:pointer}</style><header>OpenClockwork SmartTerminal | Administration</header><nav>'+nav+'</nav><main><h1>'+html.escape(MENU[section])+'</h1>'+body+'</main></html>'

def table(fields):
    return "<table>"+"".join("<tr><th>"+html.escape(k)+"</th><td>"+html.escape(str(v))+"</td></tr>" for k,v in fields.items())+"</table>"

def status():
    url = config.url
    mode = config.mode
    fields = {"Server (aktiv)": url, "Betriebsmodus": mode, "Verbindung": "Nicht verbunden", "Terminal": "-", "PIN verfügbar": "-"}
    client = None
    try:
        if mode == "live":
            client = OpenClockwork(url, Path(config.token_file).read_text().strip(), allow_http=config.allow_http)
            data = client.kiosk()
            fields.update({"Verbindung":"Verbunden", "Terminal":data["terminal"]["name"], "PIN verfügbar":"Ja" if data["pinAvailable"] else "Nein"})
    except Exception:
        fields["Verbindung"] = "Verbindungsfehler"
    finally:
        if client:
            client.close()
    return fields

def tls_panel(warnings_only=False):
    from app.tls_status import certificate_status
    level, fields = certificate_status()
    if warnings_only and level == "ok":
        return ""
    if warnings_only:
        return '<p role="alert"><strong>TLS: '+html.escape(fields["Status"])+'</strong> – <a href="/security">Zertifikat prüfen</a></p>'
    return '<h2>Lokales TLS-Zertifikat</h2>'+table(fields)+'<p>Geprüft wird das tatsächlich ausgelieferte Zertifikat. Dies ist eine Ablaufkontrolle, keine Vertrauensprüfung. Die Erneuerung über die Oberfläche folgt separat.</p>'

@app.get("/", response_class=HTMLResponse)
def dashboard(_=Depends(authenticate)):
    return page("", tls_panel(warnings_only=True)+table(status())+'<p><a href="/">Status aktualisieren</a></p>')

def tls_renew_form():
    return ('<h2>Zertifikat erneuern</h2><p>Nur über HTTPS. Nach der Erneuerung muss das neue Zertifikat auf den Clients erneut als vertrauenswürdig installiert werden.</p>'
            '<form method="post" action="/security/renew"><input type="hidden" name="csrf" value="'+CSRF+'">'
            '<label>Gültigkeit<select name="days"><option>90</option><option>180</option><option selected>365</option><option>730</option></select></label>'
            '<label><input type="checkbox" name="confirm" value="yes" required style="width:auto"> Zertifikat und Schlüssel ersetzen</label><button>Erneuerung starten</button></form>')

@app.post("/security/renew", response_class=HTMLResponse)
async def renew_certificate(request: Request, _=Depends(authenticate)):
    if not https_authority or request.headers.get("host") != https_authority or request.url.scheme != "https":
        raise HTTPException(403, "HTTPS erforderlich")
    form = parse_qs((await request.body()).decode("utf-8"))
    if not secrets.compare_digest(form.get("csrf", [""])[0].encode(), CSRF.encode()) or form.get("confirm") != ["yes"]:
        raise HTTPException(403, "Bestätigung erforderlich")
    days = form.get("days", [])
    if days not in [["90"], ["180"], ["365"], ["730"]]:
        raise HTTPException(400, "Ungültige Gültigkeitsdauer")
    import subprocess
    import time
    from app.tls_status import certificate_status
    import json
    before = json.dumps(certificate_status()[1], ensure_ascii=False)
    def record(outcome, elapsed):
        after = json.dumps(certificate_status()[1], ensure_ascii=False)
        with sqlite3.connect(DB) as db:
            db.execute("CREATE TABLE IF NOT EXISTS tls_history (id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, days INTEGER, result TEXT, duration REAL, before_status TEXT, after_status TEXT)")
            db.execute("INSERT INTO tls_history(days,result,duration,before_status,after_status) VALUES(?,?,?,?,?)", (int(days[0]),outcome,elapsed,before,after))
    started = time.monotonic()
    try:
        result = await asyncio.to_thread(subprocess.run, ["/usr/bin/systemctl", "--no-ask-password", "start", "smartterminal-tls-renew@" + days[0] + ".service"], capture_output=True, timeout=190)
    except subprocess.TimeoutExpired:
        await asyncio.to_thread(record, "Unbekannt", round(time.monotonic()-started,1))
        return page("security", '<h2>Ergebnis noch unbekannt</h2><p>Zeitlimit der Statusabfrage erreicht. Systemdienst prüfen, nicht erneut starten.</p><p><a href="/security">Zertifikatsstatus prüfen</a></p>')
    elapsed = round(time.monotonic() - started, 1)
    await asyncio.to_thread(record, "Fehler" if result.returncode else "Erfolgreich", elapsed)
    if result.returncode:
        return page("security", '<h2>Erneuerung fehlgeschlagen</h2><p>Systemdienst meldet einen Fehler. Dienstprotokoll und Zertifikat prüfen.</p><p><a href="/security">Zurück</a></p>')
    return page("security", '<h2>Zertifikat erfolgreich erneuert</h2><p>Systemdienst erfolgreich beendet. Dauer: '+str(elapsed)+' Sekunden.</p>'+tls_panel()+'<p>Das neue Zertifikat muss auf den Clients erneut als vertrauenswürdig installiert werden.</p><p><a href="/security/certificate.crt" download>Neues Zertifikat herunterladen</a> | <a href="/security">Zurück</a></p>')

@app.get("/security/history", response_class=HTMLResponse)
def tls_history(_=Depends(authenticate)):
    with sqlite3.connect(DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS tls_history (id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, days INTEGER, result TEXT, duration REAL, before_status TEXT, after_status TEXT)")
        rows = db.execute("SELECT created_at, days, result, duration, before_status, after_status FROM tls_history ORDER BY id DESC LIMIT 100").fetchall()
    body = "<h2>Zertifikatshistorie</h2><p>Über diese Administration ausgeführte Erneuerungen, ab Einführung der Historie. Zeiten in UTC.</p>"
    for date, days, result, duration, before, after in rows:
        body += table({"Zeitpunkt":date,"Gültigkeit":str(days)+" Tage","Ergebnis":result,"Dauer":str(duration)+" s","Vorher":before,"Nachher":after})
    if not rows:
        body += "<p>Noch keine Einträge.</p>"
    return page("security", body+'<p><a href="/security">Zurück</a></p>')

@app.get("/security/certificate.crt")
def download_certificate(_=Depends(authenticate)):
    from fastapi.responses import Response
    try:
        pem = Path("/etc/smartterminal/central-local.crt").read_bytes()
        import ssl
        if len(pem) > 16384 or pem.count(b"-----BEGIN CERTIFICATE-----") != 1 or b"PRIVATE KEY" in pem:
            raise ValueError("Invalid public certificate")
        ssl.PEM_cert_to_DER_cert(pem.decode("ascii"))
    except (OSError, ValueError):
        raise HTTPException(503, "Öffentliches Zertifikat nicht verfügbar")
    return Response(pem, media_type="application/x-pem-file", headers={
        "Content-Disposition": 'attachment; filename="smartterminal-local.crt"'
    })

@app.get("/{section}", response_class=HTMLResponse)
def section_page(section: str, _=Depends(authenticate)):
    if section == "rfid":
        return RedirectResponse("/plugins", status_code=303)
    if section not in MENU:
        raise HTTPException(404)
    if section == "server":
        body = table(status()) + '<h2>Serveradresse vorbereiten</h2><form method="post" action="/server"><input type="hidden" name="csrf" value="'+CSRF+'"><label>Neue Serveradresse<input name="url" required maxlength="250" value="'+html.escape(draft(), quote=True)+'"></label><button>Entwurf speichern</button></form><p>Nur Entwurf: keine Verbindung zum neuen Server und keine Änderung am Stempeldienst. Der Status oben prüft ausschließlich den aktiven Server.</p>' + '<form method="post" action="/server/test"><input type="hidden" name="csrf" value="'+CSRF+'"><button>Gespeicherten Entwurf testen</button></form>'
    elif section == "terminal":
        body = table(status()) + table({"Konfigurationsquelle": "Zentrale Datei" if os.getenv("SMARTTERMINAL_CONFIG_FILE") else "Systemd-Umgebung", "Gerätetoken vorhanden": "Ja" if config.token_file and Path(config.token_file).is_file() else "Nein"}) + '<h2>Gerätekopplung vorbereiten</h2><form method="post" action="/terminal/prepare"><input type="hidden" name="csrf" value="'+CSRF+'"><label>Gerätename<input name="name" maxlength="120" required value="'+html.escape(device_name(), quote=True)+'"></label><button>Gerätenamen speichern</button></form><p>Die bestehende Kopplung bleibt bis zur bestätigten Neukopplung aktiv.</p>' + pairing_form()
    elif section == "central":
        body = central_page()
    elif section == "plugins":
        body = plugin_settings_page()
    elif section == "security":
        body = tls_renew_form() + tls_panel() + '<p><a href="/security/history">Zertifikatshistorie</a></p>' + '<p><a href="/security/certificate.crt" download>Öffentliches Zertifikat herunterladen</a></p><p>Vor der Installation den SHA-256-Fingerabdruck über einen vertrauenswürdigen Weg vergleichen.</p>'
    elif section == "system":
        import platform, shutil
        disk = shutil.disk_usage("/")
        body = table({"Hostname":platform.node(),"Betriebssystem":platform.system(),"Architektur":platform.machine(),"Freier Speicher":f"{disk.free/1024**3:.1f} GiB"})
    else:
        body = "<p>Dieses Modul ist noch nicht implementiert.</p>"
    return page(section, body)

@app.post("/server")
async def save_server(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
        if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
            raise HTTPException(403)
        url = form.get("url",[""])[0].strip()
        parsed = urlsplit(url)
        if len(url)>250 or any(ord(x)<33 for x in url) or parsed.scheme not in ("http","https") or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("","/") or parsed.query or parsed.fragment or parsed.port == 0:
            raise ValueError()
    except (ValueError, UnicodeError):
        raise HTTPException(400,"Ungültige Serveradresse")
    draft()
    with sqlite3.connect(DB) as db:
        db.execute("INSERT INTO settings(key,value) VALUES('server_draft',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(url.rstrip("/"),))
    return RedirectResponse("/server", status_code=303)

@app.post("/server/test", response_class=HTMLResponse)
async def test_server(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    url = draft()
    fields = {"Serverentwurf": url, "Ergebnis": "Nicht getestet"}
    # Only the configured server may be contacted in this prototype.
    # Never send the device token or follow redirects during a health probe.
    if url.rstrip("/") != config.url.rstrip("/"):
        fields["Ergebnis"] = "Andere Server sind erst nach ausdrücklicher Freigabe testbar."
    else:
        try:
            async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client:
                async with client.stream("GET", url.rstrip("/")+"/api/health") as response:
                    response.raise_for_status()
                    payload = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=4096):
                        payload.extend(chunk)
                        if len(payload)>16384:
                            raise ValueError("Response too large")
                    import json
                    data = json.loads(payload)
                    if not isinstance(data, dict):
                        raise ValueError("Invalid response")
                    fields["HTTP-Status"] = response.status_code
                    fields["API-Version"] = str(data.get("version","Nicht angegeben"))[:100]
                    fields["Ergebnis"] = "Health-Endpunkt erreichbar"
        except Exception:
            fields["Ergebnis"] = "Verbindungstest fehlgeschlagen"
    return page("server", table(fields)+'<p>Keine Konfiguration geändert und kein Gerätetoken übertragen.</p><p><a href="/server">Zurück</a></p>')

def device_name():
    draft()
    with sqlite3.connect(DB) as db:
        row = db.execute("SELECT value FROM settings WHERE key='device_name'").fetchone()
        return row[0] if row else "SmartTerminal-01"

@app.post("/terminal/prepare")
async def prepare_terminal(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    name = form.get("name",[""])[0].strip()
    if not 1 <= len(name) <= 120 or not name.isprintable():
        raise HTTPException(400,"Ungültiger Gerätename")
    draft()
    with sqlite3.connect(DB) as db:
        db.execute("INSERT INTO settings(key,value) VALUES('device_name',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(name,))
    return RedirectResponse("/terminal",status_code=303)

pair_lock = asyncio.Lock()

def pairing_form():
    if config.mode != "live" or os.getenv("SMARTTERMINAL_WEB_PAIR") != "1":
        return "<p>Web-Kopplung deaktiviert.</p>"
    return '<h2>Terminal koppeln</h2><form method="post" action="/terminal/pair"><input type="hidden" name="csrf" value="'+CSRF+'"><label>Kopplungscode<input type="password" name="code" minlength="8" maxlength="20" required autocomplete="off"></label><p>Gerätename: '+html.escape(device_name())+'</p><label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> Aktive lokale Kopplung ersetzen. Der Server kann bisherige Geräte des Zielterminals widerrufen.</label><p><button>Terminal koppeln</button></p></form>'

@app.post("/terminal/pair", response_class=HTMLResponse)
async def web_pair(request: Request, _=Depends(authenticate)):
    if config.mode != "live" or os.getenv("SMARTTERMINAL_WEB_PAIR") != "1":
        raise HTTPException(403)
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()) or form.get("confirm") != ["yes"]:
        raise HTTPException(403)
    code = form.get("code",[""])[0].strip()
    if not 8 <= len(code) <= 20:
        raise HTTPException(400,"Ungültiger Kopplungscode")
    if pair_lock.locked():
        raise HTTPException(409,"Kopplung läuft bereits")
    async with pair_lock:
        target = Path(config.token_file)
        temp = None
        pending = target.with_name(target.name + ".pending")
        result = "Kopplung fehlgeschlagen. Serverstatus prüfen; nicht blind erneut koppeln."
        try:
            if pending.exists():
                raise ValueError("Pending pairing exists")
            # Reserve writable storage before consuming a one-time pairing code.
            fd, temp = tempfile.mkstemp(prefix=".pair-", dir=target.parent)
            with os.fdopen(fd,"w") as out:
                async with httpx.AsyncClient(base_url=config.url.rstrip("/")+"/api/", timeout=10, follow_redirects=False, trust_env=False) as client:
                    response = await client.post("terminals/pair", json={"pairingCode":code,"deviceName":device_name()})
                    response.raise_for_status()
                    token = response.json()["deviceToken"]
                    if not isinstance(token,str) or not token.startswith("octd_") or not 32 <= len(token) <= 256 or not token.isascii() or not all(ch.isalnum() or ch in "_-" for ch in token):
                        raise ValueError("Invalid token")
                    out.write(token+"\n")
                    out.flush()
                    os.fsync(out.fileno())
                    os.replace(temp,pending)
                    temp = None
                    state = await client.get("terminals/kiosk",headers={"Authorization":"Bearer "+token})
                    state.raise_for_status()
                    data = state.json()
                    if not data["pinAvailable"] or data["requiresLocation"]:
                        raise ValueError("Incompatible terminal")
                    name = data["terminal"]["name"]
                    os.replace(pending,target)
                    result = "Gekoppelt: "+str(name)
        except Exception:
            if pending.exists():
                result = "Neues Token gesichert, aber nicht aktiviert. Administrator muss Kopplungsstatus prüfen. Keine erneute Kopplung durchführen."
        finally:
            if temp:
                Path(temp).unlink(missing_ok=True)
    return page("terminal",table({"Ergebnis":result})+'<p><a href="/terminal">Zurück</a></p>')


def nfc_status_fields():
    import json
    import time
    try:
        with Path("/run/smartterminal-nfc/status.json").open() as stream:
            data = json.loads(stream.read(8192))
        age = time.time() - float(data["updated"])
        if not 0 <= age <= 10:
            return {"Dienststatus": "Status veraltet – Dienst prüfen"}
        states = {"waiting": "Wartet auf Karte", "card_present": "Karte erkannt",
                  "no_reader": "Kein Leser", "select_reader": "Leserauswahl erforderlich",
                  "unavailable": "PC/SC nicht verfügbar"}
        fields = {"Dienststatus": "Status aktuell", "Version": str(data.get("version", "?")),
                  "NFC-Status": states.get(data.get("state"), "Unbekannt"),
                  "Lesegerät": str(data.get("reader", "Nicht verfügbar"))}
        if data.get("state") == "card_present":
            fields.update({"UID verfügbar": "Ja" if data.get("uid_available") else "Nein",
                           "UID-Länge": str(data.get("uid_length") or "Unbekannt"),
                           "Zufällige UID": "Vermutlich" if data.get("possibly_random") else "Nicht festgestellt",
                           "ATR verfügbar": "Ja" if data.get("atr_available") else "Nein"})
            fields["Zentrale Kartenprüfung"] = {
                "checking": "Prüfung läuft",
                "recognized": "Karte zentral bekannt",
                "not_recognized": "Unbekannt oder gesperrt",
                "unsupported": "Nicht unterstützte Kartenkennung",
                "not_configured": "Zentrale nicht konfiguriert",
                "terminal_denied": "Terminal nicht berechtigt",
                "unavailable": "Zentrale nicht erreichbar"
            }.get(data.get("central_status"), "Noch nicht geprüft")
        return fields
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"Dienststatus": "Keine lesbare Statusdatei – Dienst prüfen"}


@app.get("/plugins/nfc-status/data")
def nfc_status_data(_=Depends(authenticate)):
    return nfc_status_fields()


@app.get("/plugins/nfc-status/live.js")
def nfc_status_script(_=Depends(authenticate)):
    from fastapi.responses import Response
    return Response("""(() => {
    const target = document.getElementById('nfc-live');
    if (!target) return;
    async function refresh() {
        try {
            const response = await fetch('/plugins/nfc-status/data', {
                cache: 'no-store', credentials: 'same-origin',
                signal: AbortSignal.timeout(5000)
            });
            if (!response.ok) throw new Error('HTTP');
            const fields = await response.json();
            const table = document.createElement('table');
            for (const [key, value] of Object.entries(fields)) {
                const row = table.insertRow();
                const heading = document.createElement('th');
                heading.textContent = key;
                row.appendChild(heading);
                row.insertCell().textContent = String(value);
            }
            target.replaceChildren(table);
        } catch {
            target.textContent = 'Live-Status nicht erreichbar – erneuter Versuch folgt.';
        } finally {
            setTimeout(refresh, 1000);
        }
    }
    refresh();
})();""", media_type="application/javascript")


def nfc_live_panel():
    return '<div id="nfc-live">' + table(nfc_status_fields()) + '</div><script src="/plugins/nfc-status/live.js" defer></script><p>Live-Status: automatische Aktualisierung jede Sekunde.</p>'


NFC_UNIT = "smartterminal-nfc.service"
NFC_ACTIONS = {"start", "stop", "restart", "enable", "disable", "activate", "deactivate"}


def nfc_systemctl(action):
    import subprocess
    if action not in NFC_ACTIONS | {"is-active", "is-enabled", "logs"}:
        raise ValueError("Invalid action")
    if action in {"activate", "deactivate"}:
        sequence = ("enable", "start") if action == "activate" else ("disable", "stop")
        for step in sequence:
            result = nfc_systemctl(step)
            if result.returncode:
                return subprocess.CompletedProcess([], result.returncode, "", "Teilschritt "+step+" fehlgeschlagen; Dienstzustand prüfen: "+result.stderr)
        return result
    if action in {"enable", "disable", "logs"}:
        import socket
        import json
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(20)
                conn.connect("/run/smartterminal-system.sock")
                conn.sendall((action + "\n").encode())
                with conn.makefile("rb") as stream:
                    result = json.loads(stream.readline(100000))
            return subprocess.CompletedProcess([], int(result["returncode"]), str(result.get("stdout", "")), str(result["stderr"]))
        except (OSError, ValueError, KeyError, TypeError):
            return subprocess.CompletedProcess([], 1, "", "System Helper nicht erreichbar oder ungültige Antwort")
    return subprocess.run(["/usr/bin/systemctl", "--no-ask-password", action, NFC_UNIT],
                          capture_output=True, text=True, timeout=15, check=False)


def nfc_controls():
    try:
        fields = {"systemd": nfc_systemctl("is-active").stdout.strip(),
                  "Autostart": nfc_systemctl("is-enabled").stdout.strip()}
    except (OSError, __import__("subprocess").TimeoutExpired):
        fields = {"systemd": "Nicht erreichbar"}
    buttons = "".join('<button name="action" value="'+a+'">'+label+'</button> ' for a,label in
                      [("activate","Plugin aktivieren"),("deactivate","Plugin deaktivieren"),("start","Starten"),("stop","Stoppen"),("restart","Neu starten"),
                       ("enable","Autostart aktivieren"),("disable","Autostart deaktivieren")])
    return table(fields) + '<p><a href="/plugins/nfc-logs">NFC-Dienstprotokoll</a></p><form method="post" action="/plugins/nfc-control"><input type="hidden" name="csrf" value="'+CSRF+'">'+buttons+'</form>'


@app.post("/plugins/nfc-control", response_class=HTMLResponse)
async def nfc_control(request: Request, _=Depends(authenticate)):
    import subprocess
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=2)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    action = form.get("action",[""])[0]
    if action not in NFC_ACTIONS:
        raise HTTPException(400)
    try:
        result = await run_in_threadpool(nfc_systemctl, action)
        message = "Aktion erfolgreich" if result.returncode == 0 else "Aktion fehlgeschlagen: " + result.stderr[:1000]
    except (OSError, subprocess.TimeoutExpired):
        message = "Dienststeuerung nicht erreichbar oder Zeitlimit überschritten"
    return page("plugins", "<p>"+html.escape(message)+'</p><p><a href="/plugins/nfc-status">Zurück zum NFC-Status</a></p>')


@app.get("/plugins/nfc-logs", response_class=HTMLResponse)
def nfc_logs(_=Depends(authenticate)):
    result = nfc_systemctl("logs")
    output = result.stdout if result.returncode == 0 else result.stderr
    return page("plugins", "<h2>NFC-Dienstprotokoll</h2><pre style='white-space:pre-wrap;overflow-wrap:anywhere'>"+html.escape(output)+"</pre>"+'<p><a href="/plugins/nfc-logs">Aktualisieren</a> | <a href="/plugins/nfc-status">Zurück</a></p>')


def nfc_dependencies():
    from importlib.metadata import version, PackageNotFoundError
    try:
        pyscard = version("pyscard")
    except PackageNotFoundError:
        pyscard = "Nicht installiert"
    return "<h2>Plugin-Installation</h2>"+table({"Verwaltungsstand":"1.4.7","pyscard":pyscard,"System Helper Socket":"Vorhanden" if Path("/run/smartterminal-system.sock").is_socket() else "Fehlt"})


NFC_CONFIG = Path("/var/lib/smartterminal-admin/nfc-reader.json")


def nfc_reader_config():
    import json
    try:
        selected = json.loads(NFC_CONFIG.read_text())["reader"]
    except (OSError, ValueError, KeyError, TypeError):
        selected = ""
    status, devices = pcsc_devices()
    options = '<option value="">Automatisch (ein Leser)</option>'
    for device in dict.fromkeys(devices):
        options += '<option value="'+html.escape(reader_id(device), quote=True)+'"'+(" selected" if device == selected else "")+'>'+html.escape(device)+'</option>'
    return "<h2>Lesegeräteauswahl</h2>"+table({"PC/SC":status,"Gespeicherter Leser":selected or "Automatisch"})+'<form method="post" action="/plugins/nfc-config"><input type="hidden" name="csrf" value="'+CSRF+'"><select name="reader">'+options+'</select><button>Speichern</button></form><p>Nach dem Speichern NFC-Dienst neu starten.</p>'


@app.post("/plugins/nfc-config", response_class=HTMLResponse)
async def nfc_config_save(request: Request, _=Depends(authenticate)):
    import json
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=2, keep_blank_values=True)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    choice = form.get("reader",[""])[0]
    _, devices = await run_in_threadpool(pcsc_devices)
    matches = [d for d in dict.fromkeys(devices) if reader_id(d) == choice]
    if choice and len(matches) != 1:
        raise HTTPException(400, "Leser nicht verfügbar")
    with tempfile.NamedTemporaryFile(mode="w", dir=NFC_CONFIG.parent, delete=False) as stream:
        tmp = Path(stream.name)
        json.dump({"reader": matches[0] if choice else ""}, stream)
    try:
        tmp.replace(NFC_CONFIG)
    finally:
        tmp.unlink(missing_ok=True)
    return RedirectResponse("/plugins/nfc-status", status_code=303)


@app.get("/plugins/nfc-status", response_class=HTMLResponse)
def nfc_status_page(_=Depends(authenticate)):
    return page("plugins", "<h2>NFC-Hintergrunddienst</h2>" + nfc_live_panel() + nfc_controls() + nfc_reader_config() + nfc_dependencies() +
                '<p><a href="/plugins/cards">Kartenverwaltung</a> | <a href="/plugins/nfc-status">Status aktualisieren</a> | <a href="/plugins">Zurück</a></p>')


def plugin_settings_page():
    draft()
    with sqlite3.connect(DB) as db:
        saved = dict(db.execute("SELECT key,value FROM settings WHERE key LIKE 'plugin_requested:%'"))
    body = "<p>Plugin-Schnittstelle: "+str(API_VERSION)+"</p><p>Geplante Module können vorgemerkt werden. Eine Vormerkung lädt keinen Code und aktiviert keine Buchungsmethode.</p>"
    for p in catalog():
        requested = saved.get("plugin_requested:"+p.id) == "1"
        body += "<h2>"+html.escape(p.name)+"</h2>"+table({"Plugin-ID":p.id,"Typ":p.kind,"Status":p.status})
        if p.id == "pin":
            body += table({"Version": PIN_VERSION, "Lokaler Selbsttest": "Bestanden" if pin_self_test() else "Fehlgeschlagen", "Abhängigkeiten": "Keine zusätzlichen"}) + "<p>Geschützt: PIN bleibt verfügbar. Selbsttest ohne Serveranfrage oder Buchung.</p>"
        elif p.id == "simulator":
            body += table({"Version":READER_VERSION,"Selbsttest":"Bestanden" if reader_self_test() else "Fehlgeschlagen"}) + '<p>Isolierter Lesegerätetest, auch im Live-Modus. Keine Buchung.</p><form method="post" action="/plugins/read-test"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="reader" value="simulator"><select name="value"><option value="rfid">RFID</option><option value="nfc">NFC</option><option value="qr">QR-Code</option><option value="wifi">WLAN</option><option value="bluetooth">Bluetooth</option></select> <button>Simulieren</button></form>'
        else:
            body += '<form method="post" action="/plugins/settings"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="plugin" value="'+html.escape(p.id,quote=True)+'"><input type="hidden" name="requested" value="'+("0" if requested else "1")+'"><p>Vorgemerkt: '+("Ja" if requested else "Nein")+'</p><button>'+("Vormerkung entfernen" if requested else "Zur Aktivierung vormerken")+'</button></form>'
        if p.id == "rfid_hid":
            body += '<p>Diagnose für Tastatur-Lesegeräte. Eingabefeld fokussieren und Testkarte scannen.</p><form method="post" action="/plugins/read-test"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="reader" value="rfid_hid"><input name="value" maxlength="128" autocomplete="off" required><button>Lesetest</button></form>'
        if p.id == "nfc_pcsc":
            body += "<h3>NFC-Hintergrunddienst</h3>" + nfc_live_panel() + '<p><a href="/plugins/nfc-status">Status aktualisieren</a></p>'
            body += '<form method="post" action="/plugins/read-test"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="reader" value="nfc_pcsc"><button>Lesegeräte suchen</button></form>'
    return body

@app.post("/plugins/settings")
async def save_plugin_settings(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    plugin = form.get("plugin",[""])[0]
    requested = form.get("requested",[""])[0]
    if plugin not in {p.id for p in catalog() if p.id not in {"pin","simulator"}} or requested not in {"0","1"}:
        raise HTTPException(400,"Ungültige Plugin-Einstellung")
    draft()
    with sqlite3.connect(DB) as db:
        db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",("plugin_requested:"+plugin,requested))
    return RedirectResponse("/plugins",status_code=303)


@app.post("/plugins/read-test", response_class=HTMLResponse)
async def reader_test(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=4)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    reader = form.get("reader",[""])[0]
    value = form.get("value",[""])[0]
    extra = ""
    try:
        if reader == "nfc_card":
            from starlette.concurrency import run_in_threadpool
            state = await run_in_threadpool(nfc_systemctl, "is-active")
            if state.stdout.strip() not in {"inactive", "failed"}:
                fields = {"Status": "Bitte zuerst NFC-Hintergrunddienst stoppen."}
            else:
                fields = await run_in_threadpool(pcsc_card_test, value)
        elif reader == "nfc_pcsc":
            from starlette.concurrency import run_in_threadpool
            status, devices = await run_in_threadpool(pcsc_devices)
            fields = {"Status":status,"Lesegeräte":", ".join(devices) or "Keine erkannt"}
            if devices:
                options = "".join('<option value="'+reader_id(d)+'">'+html.escape(d)+'</option>' for d in devices)
                extra = '<p>Nach dem Start Karte innerhalb von 15 Sekunden auflegen, dann wieder entfernen.</p><form method="post" action="/plugins/read-test"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="reader" value="nfc_card"><select name="value">'+options+'</select> <button>Kartentest starten</button></form>'
        elif reader in {"simulator","rfid_hid"}:
            event = (SimulatorReader() if reader == "simulator" else HIDReader()).read(value)
            fields = {"Quelle":event.source,"Typ":event.kind,"Testwert":event.value if event.simulated else "•••• ("+str(len(event.value))+" Zeichen)","Simulation":"Ja" if event.simulated else "Nein"}
        else:
            raise ValueError("Unknown reader")
    except ValueError:
        fields = {"Status":"Ungültige Testeingabe"}
    return page("plugins",table(fields)+extra+'<p>Keine Authentifizierung, keine Buchung, keine Speicherung des Kartenwerts.</p><p><a href="/plugins">Zurück</a></p>')


@app.get("/plugins/cards", response_class=HTMLResponse)
def cards_page(_=Depends(authenticate)):
    from app.plugins.cards import list_cards
    body = "<h2>NFC-Kartenverwaltung (1.5.0-dev)</h2><p>Lokale Kartenkennungen; keine Authentifizierung oder Buchung.</p>"
    body += '<p>Karte zunächst entfernen. Registrierung starten, dann Karte zweimal auflegen und jeweils entfernen.</p><form id="card-enrollment" method="post" action="/plugins/cards/register"><input type="hidden" name="csrf" value="'+CSRF+'"><input name="name" maxlength="120" required placeholder="Kartenname"><button>Neue NFC-Karte registrieren</button></form><button id="enrollment-cancel" type="button" disabled>Registrierung abbrechen</button><p id="enrollment-progress" role="status"></p><script src="/plugins/cards/live.js" defer></script>'
    for card in list_cards():
        body += table({"ID":str(card["id"]), "Name":card["name"], "Kennung":"••••"+card["uid"][-4:], "Status":"Aktiv" if card["enabled"] else "Gesperrt", "Erstellt":card["created_at"]})
        body += '<form method="post" action="/plugins/cards/change"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="id" value="'+str(card["id"])+'"><button name="action" value="'+("disable" if card["enabled"] else "enable")+'">'+("Sperren" if card["enabled"] else "Aktivieren")+'</button> <button name="action" value="delete">Löschen</button></form>'
    if not list_cards():
        body += "<p>Noch keine Karten registriert.</p>"
    return page("plugins",body+'<p><a href="/plugins/nfc-status">Zurück zum NFC-Status</a></p>')


@app.post("/plugins/cards/change")
async def cards_change(request: Request, _=Depends(authenticate)):
    from app.plugins.cards import change_card
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=3)
        if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
            raise HTTPException(403)
        card_id = int(form.get("id",[""])[0])
        action = form.get("action",[""])[0]
        if action == "delete":
            from app.plugins.cards import list_cards
            card = next((c for c in await run_in_threadpool(list_cards) if c["id"] == card_id), None)
            if card is None:
                raise ValueError("Karte nicht gefunden")
            return page("plugins", "<h2>Karte wirklich löschen?</h2><p>"+html.escape(card["name"])+"</p>"+'<form method="post" action="/plugins/cards/change"><input type="hidden" name="csrf" value="'+CSRF+'"><input type="hidden" name="id" value="'+str(card_id)+'"><button name="action" value="confirm-delete">Endgültig löschen</button></form><p><a href="/plugins/cards">Abbrechen</a></p>')
        await run_in_threadpool(change_card, card_id, "delete" if action == "confirm-delete" else action)
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(400, "Ungültige Kartenaktion") from exc
    return RedirectResponse("/plugins/cards",status_code=303)


def enrollment_read():
    import json, time
    try:
        with open("/run/smartterminal-nfc/status.json") as stream:
            data = json.loads(stream.read(8192))
        if not 0 <= time.time()-data["updated"] <= 3:
            return {}
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return {}


from threading import Lock, Event
_enrollment_cancel = Event()
_enrollment_commit_lock = Lock()
_enrollment_lock = Lock()
_enrollment_progress = "Bereit"

def enroll_card(name, central=False):
    global _enrollment_progress
    import time
    from app.plugins.cards import register
    if not _enrollment_lock.acquire(blocking=False):
        raise ValueError("Registrierung läuft bereits")
    try:
        _enrollment_cancel.clear()
        if enrollment_read().get("state") != "waiting":
            raise ValueError("NFC-Dienst nicht bereit oder Karte noch aufgelegt")
        _enrollment_progress = "Karte zum ersten Mal auflegen"
        deadline = time.monotonic()+45
        first = None
        first_event = None
        removed = False
        while time.monotonic() < deadline:
            if _enrollment_cancel.is_set():
                raise ValueError("Registrierung abgebrochen")
            data = enrollment_read()
            state = data.get("state")
            if state not in ("waiting", "card_present"):
                raise ValueError("NFC-Leser nicht verfügbar")
            if state == "waiting" and first is not None:
                removed = True
                _enrollment_progress = "Karte erneut auflegen"
            if state == "card_present":
                uid = data.get("uid")
                event = data.get("event_id")
                if not uid or not event:
                    raise ValueError("Keine lesbare UID")
                if data.get("possibly_random"):
                    raise ValueError("Möglicherweise zufällige UID; Registrierung abgelehnt")
                if first is None:
                    first, first_event = uid, event
                    _enrollment_progress = "Karte entfernen"
                elif removed and event != first_event:
                    with _enrollment_commit_lock:
                        if _enrollment_cancel.is_set():
                            raise ValueError("Registrierung abgebrochen")
                        if central:
                            return propose_central_card(first, uid, name)
                        return register(first, uid, name)
            time.sleep(0.2)
        raise ValueError("Zeitlimit: Karte zweimal auflegen und dazwischen entfernen")
    finally:
        _enrollment_progress = "Bereit"
        _enrollment_lock.release()


@app.post("/plugins/cards/register", response_class=HTMLResponse)
async def cards_register(request: Request, _=Depends(authenticate)):
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=2)
        if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
            raise HTTPException(403)
        name = form.get("name",[""])[0].strip()
        if not 1 <= len(name) <= 120:
            raise ValueError("Ungültiger Kartenname")
        await run_in_threadpool(enroll_card, name)
    except (ValueError, UnicodeError) as exc:
        return page("plugins","<p>"+html.escape(str(exc))+'</p><p><a href="/plugins/cards">Zurück</a></p>')
    return RedirectResponse("/plugins/cards",status_code=303)


@app.get("/plugins/cards/progress")
def cards_progress(_=Depends(authenticate)):
    from fastapi.responses import JSONResponse
    return JSONResponse({"message": _enrollment_progress}, headers={"Cache-Control":"no-store"})


@app.get("/plugins/cards/live.js")
def cards_live_script(_=Depends(authenticate)):
    from fastapi.responses import Response
    return Response("""(() => {
const form = document.getElementById('card-enrollment');
const status = document.getElementById('enrollment-progress');
const cancel = document.getElementById('enrollment-cancel');
cancel.addEventListener("click", async () => {
 cancel.disabled = true;
 try {
  const response = await fetch("/plugins/cards/cancel", {method:"POST", body:new URLSearchParams({csrf:form.elements.csrf.value})});
  if (!response.ok) throw new Error();
  status.textContent = "Abbruch angefordert";
 } catch (_) { status.textContent = "Abbruch nicht bestätigt"; cancel.disabled = false; }
});
if (!form || !status) return;
form.addEventListener('submit', async event => {
 event.preventDefault();
 const button = form.querySelector('button');
 if (button.disabled) return;
 const body = new URLSearchParams(new FormData(form));
 button.disabled = true;
 status.textContent = 'Registrierung startet – Karte noch nicht auflegen';
 let running = true;
 async function poll() {
   if (!running) return;
   try {
     const response = await fetch('/plugins/cards/progress', {cache:'no-store'});
     if (response.ok) {
       const data = await response.json();
       if (running && data.message !== 'Bereit') { status.textContent = data.message; cancel.disabled = false; }
     }
   } catch (_) {}
   if (running) setTimeout(poll, 350);
 }
 poll();
 try {
   const response = await fetch(form.action, {method:'POST', body});
   running = false;
   if (response.redirected) { location.assign(response.url); return; }
   const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
   const paragraphs = Array.from(doc.querySelectorAll('p')).map(p => p.textContent);
   status.textContent = paragraphs.join(' ') || 'Registrierung fehlgeschlagen';
 } catch (_) {
   status.textContent = 'Verbindung unterbrochen. Kartenübersicht prüfen.';
 } finally { running = false; button.disabled = false; cancel.disabled = true; }
});
})();""", media_type="application/javascript", headers={"Cache-Control":"no-store"})


@app.post("/plugins/cards/cancel")
async def cards_cancel(request: Request, _=Depends(authenticate)):
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=1)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    def cancel():
        with _enrollment_commit_lock:
            if _enrollment_lock.locked():
                _enrollment_cancel.set()
    await run_in_threadpool(cancel)
    return {"requested": True}


# Central credentials are provisioned locally by the system administrator.
CENTRAL_CONFIG = Path("/etc/smartterminal/central.json")

def central_page():
    fields = {"Konfiguration": "Nicht eingerichtet", "Verbindung": "Nicht getestet"}
    try:
        import json
        data = json.loads(CENTRAL_CONFIG.read_text())
        fields["Konfiguration"] = "Vorhanden"
        fields["Server"] = str(data["url"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    # Only link to a configured HTTPS origin. Never expose the terminal token.
    admin_link = ""
    try:
        origin = urlsplit(fields.get("Server", ""))
        if (origin.scheme == "https" and origin.hostname and not origin.username
                and not origin.password and origin.path in ("", "/")
                and not origin.query and not origin.fragment):
            if origin.hostname in ("127.0.0.1", "localhost"):
                host = os.getenv("SMARTTERMINAL_HTTPS_HOST") or os.getenv("SMARTTERMINAL_LAN_HOST", "")
                if host and all(c in "0123456789." for c in host):
                    origin = urlsplit("https://" + host + ":" + str(origin.port or 443))
                else:
                    origin = None
            if origin:
                href = html.escape(origin.geturl().rstrip("/") + "/admin", quote=True)
                admin_link = '<p><a href="' + href + '" target="_blank" rel="noopener noreferrer">Karten- und Terminalverwaltung öffnen</a></p>'
    except ValueError:
        pass
    return table(fields) + admin_link + '<p><a href="/central/enrollment">Zentrale Karte registrieren</a></p><p>Die Zugangsdaten werden lokal in /etc/smartterminal/central.json eingerichtet. PIN-Buchungen bleiben unabhängig.</p><form method="post" action="/central/test"><input type="hidden" name="csrf" value="'+CSRF+'"><button>Verbindung testen</button></form>'

@app.post("/central/test", response_class=HTMLResponse)
async def central_test(request: Request, _=Depends(authenticate)):
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=2)
    except (ValueError, UnicodeError):
        raise HTTPException(400)
    if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
        raise HTTPException(403)
    def probe():
        import json
        from app.central_client import CentralClient
        try:
            data = json.loads(CENTRAL_CONFIG.read_text())
            with CentralClient(data["url"], data["token"], data.get("ca_file")) as client:
                status = client.status()
            return {"Verbindung": "Verbunden", "Terminal": status["name"], "Terminal-ID": status["id"]}
        except Exception:
            return {"Verbindung": "Fehlgeschlagen", "Hinweis": "Konfiguration, Zertifikat, Netzwerk und Terminalfreigabe prüfen."}
    from starlette.concurrency import run_in_threadpool
    fields = await run_in_threadpool(probe)
    return page("central", table(fields)+'<p><a href="/central">Zurück</a></p>')

def propose_central_card(first, second, name):
    import json
    from app.central_client import CentralClient
    from app.plugins.cards import verified_uid
    verified_uid(first, second)
    try:
        data = json.loads(CENTRAL_CONFIG.read_text())
        with CentralClient(data["url"], data["token"], data.get("ca_file")) as client:
            return client.propose(first, second, name)
    except Exception as exc:
        raise ValueError("Zentrale Anfrage fehlgeschlagen – Verbindung und offene Anfragen prüfen.") from exc

@app.get("/central/enrollment", response_class=HTMLResponse)
def central_enrollment(_=Depends(authenticate)):
    return page("central", '<h2>Zentrale Kartenregistrierung</h2><p>Karte zweimal auflegen. Anschließend muss ein Administrator die Anfrage zentral freigeben.</p><form id="card-enrollment" method="post" action="/central/enrollment"><input type="hidden" name="csrf" value="'+CSRF+'"><input name="name" maxlength="120" required placeholder="Kartenname"><button>Registrierung starten</button></form><button id="enrollment-cancel" type="button" disabled>Registrierung abbrechen</button><p id="enrollment-progress" role="status"></p><script src="/plugins/cards/live.js" defer></script>')

@app.post("/central/enrollment", response_class=HTMLResponse)
async def central_enrollment_submit(request: Request, _=Depends(authenticate)):
    from starlette.concurrency import run_in_threadpool
    if request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>4096:
            raise HTTPException(413)
    try:
        form = parse_qs(raw.decode("utf-8"), max_num_fields=2)
        if not secrets.compare_digest(form.get("csrf",[""])[0].encode(), CSRF.encode()):
            raise HTTPException(403)
        name = form.get("name",[""])[0].strip()
        if not 1 <= len(name) <= 120:
            raise ValueError("Ungültiger Kartenname")
        ident = await run_in_threadpool(enroll_card, name, True)
        return page("central", "<p>Anfrage "+str(ident)+" übermittelt. Zentrale Freigabe erforderlich.</p>")
    except (ValueError, UnicodeError) as exc:
        return page("central", "<p>"+html.escape(str(exc))+"</p>")
