"""Web application with explicit host allowlist; loopback by default."""
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from app.openclockwork import OpenClockwork
from app.simulator import Simulator

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
demo = os.getenv("SMARTTERMINAL_MODE","demo") == "demo"
backend = Simulator() if demo else OpenClockwork(
    os.environ["OPENCLOCKWORK_URL"], Path(os.environ["OPENCLOCKWORK_TOKEN_FILE"]).read_text().strip(),
    allow_http=os.getenv("SMARTTERMINAL_ALLOW_HTTP")=="1")

allowed_hosts = {"127.0.0.1:8765", "localhost:8765"}
if os.getenv("SMARTTERMINAL_LAN_HTTP") == "1":
    allowed_hosts.add(os.environ["SMARTTERMINAL_LAN_HOST"] + ":8765")

@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.headers.get("host") not in allowed_hosts:
        return JSONResponse({"detail":"Invalid host"},status_code=403)
    if request.method=="POST" and request.headers.get("origin") not in {"http://" + request.headers.get("host", "")}:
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
        result = backend.identify(data.personal_no,data.pin)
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
        return backend.book(data.grant,data.action)
    except Exception:
        raise HTTPException(409,"Booking not confirmed; check server before retrying") from None
