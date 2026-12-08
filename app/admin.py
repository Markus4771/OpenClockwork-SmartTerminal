"""Web application with explicit host allowlist; loopback by default."""
import os
import secrets
import html
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, JSONResponse
from app.openclockwork import OpenClockwork

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
security = HTTPBasic()
password = Path(os.environ["SMARTTERMINAL_ADMIN_PASSWORD_FILE"]).read_text().strip()
if len(password) < 20:
    raise RuntimeError("Administrator password must contain at least 20 characters")

allowed_hosts = {"127.0.0.1:8766", "localhost:8766"}
if os.getenv("SMARTTERMINAL_LAN_HTTP") == "1":
    allowed_hosts.add(os.environ["SMARTTERMINAL_LAN_HOST"] + ":8766")

@app.middleware("http")
async def protect(request: Request, call_next):
    if request.headers.get("host") not in allowed_hosts:
        return JSONResponse({"detail": "Invalid host"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
    return response

def authenticate(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username.encode(), b"admin")
    pass_ok = secrets.compare_digest(credentials.password.encode(), password.encode())
    if not (user_ok and pass_ok):
        raise HTTPException(401, "Anmeldung erforderlich", headers={"WWW-Authenticate": "Basic"})

@app.get("/", response_class=HTMLResponse)
def dashboard(_=Depends(authenticate)):
    url = os.environ.get("OPENCLOCKWORK_URL", "")
    mode = os.environ.get("SMARTTERMINAL_MODE", "demo")
    status = "Nicht verbunden"
    name = "-"
    pin = "-"
    client = None
    try:
        if mode == "live":
            client = OpenClockwork(url, Path(os.environ["OPENCLOCKWORK_TOKEN_FILE"]).read_text().strip(), allow_http=os.getenv("SMARTTERMINAL_ALLOW_HTTP") == "1")
            data = client.kiosk()
            status = "Verbunden"
            name = data["terminal"]["name"]
            pin = "Ja" if data["pinAvailable"] else "Nein"
    except Exception:
        status = "Verbindungsfehler"
    finally:
        if client:
            client.close()
    fields = {"Server": url, "Verbindung": status, "Terminal": name, "PIN verfügbar": pin, "Betriebsmodus": mode, "RFID / NFC": "Noch nicht implementiert"}
    rows = "".join("<tr><th>"+html.escape(k)+"</th><td>"+html.escape(str(v))+"</td></tr>" for k,v in fields.items())
    return '<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SmartTerminal Administration</title><style>body{font:16px system-ui;background:#f1f5f9;color:#172033;margin:0}header{background:#172033;color:white;padding:24px}main{max-width:900px;margin:32px auto;padding:24px;background:white;border-radius:12px}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:16px;border-bottom:1px solid #ddd}a{color:#2457a7}</style><header>OpenClockwork SmartTerminal | Administration</header><main><h1>Systemübersicht</h1><table>'+rows+'</table><p><a href="/">Status aktualisieren</a></p><p>Nur lesender Zugriff – Konfigurationsänderungen noch nicht verfügbar.</p></main></html>'
