"""Web application with explicit host allowlist; loopback by default."""
import os
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from app.openclockwork import OpenClockwork
from app.config import load_config
from app.plugin_manager import identification_provider

config = load_config()
from app.simulator import Simulator

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
demo = config.mode == "demo"
simulator = Simulator() if demo else None

@contextmanager
def current_backend():
    if demo:
        yield simulator
        return
    token = Path(config.token_file).read_text().strip()
    if not token.startswith("octd_") or not 32 <= len(token) <= 256:
        raise ValueError("Invalid device token")
    client = OpenClockwork(config.url, token, allow_http=config.allow_http)
    try:
        yield client
    finally:
        client.close()

allowed_hosts = {"127.0.0.1:8765", "localhost:8765"}
if os.getenv("SMARTTERMINAL_LAN_HTTP") == "1":
    allowed_hosts.add(os.environ["SMARTTERMINAL_LAN_HOST"] + ":8765")

https_host = os.getenv("SMARTTERMINAL_HTTPS_HOST", "")
https_authority = https_host + ":8445" if https_host else None
if https_authority:
    allowed_hosts.add(https_authority)

@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.headers.get("host") not in allowed_hosts:
        return JSONResponse({"detail":"Invalid host"},status_code=403)
    host = request.headers.get("host", "")
    expected_origin = ("https://" if host == https_authority else "http://") + host
    if request.method == "POST" and request.headers.get("origin") != expected_origin:
        return JSONResponse({"detail":"Invalid origin"},status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    return response

class Identify(BaseModel):
    personal_no: str = Field(min_length=1,max_length=100)
    pin: str = Field(pattern=r"^[0-9]{8}$")

class Book(BaseModel):
    grant: str = Field(min_length=32,max_length=256)
    action: str

@app.get("/",response_class=HTMLResponse)
def index():
    return Path(__file__).with_name("kiosk.html").read_text().replace("__MODE__", "SIMULATION" if demo else "LIVE")

@app.post("/identify")
def identify(data: Identify):
    try:
        with current_backend() as backend:
            result = identification_provider('pin', backend).identify(data.personal_no,data.pin)
        if result.get("requiresLocation"):
            raise HTTPException(409,"Geofence not supported by this prototype")
        return result
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400,"Identification failed") from None

@app.post("/book")
def book(data: Book):
    try:
        with current_backend() as backend:
            return backend.book(data.grant,data.action)
    except Exception:
        raise HTTPException(409,"Booking not confirmed; check server before retrying") from None

@app.get("/nfc/selection")
def nfc_selection(seen: str = ""):
    import json
    import time
    from app.plugins.central_nfc import identify_card
    def read():
        try:
            data = json.loads(Path("/run/smartterminal-nfc/status.json").read_text())
            if data.get("state") == "card_present" and 0 <= time.time()-data["updated"] <= 3:
                return data
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        return {}
    if demo:
        return {}
    data = read()
    event = data.get("event_id")
    if not event or event == seen:
        return {}
    result = identify_card(data.get("uid", ""))
    if read().get("event_id") != event:
        return {}
    return {"event": event, "personal_no": result["personal_no"]}
