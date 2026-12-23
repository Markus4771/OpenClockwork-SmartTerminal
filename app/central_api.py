"""Central registry API. Deploy behind HTTPS; default local testing only."""
import os
import secrets
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from app.central_registry import Registry, VERSION

bearer = HTTPBearer(auto_error=False)

class CardInput(BaseModel):
    first: str = Field(max_length=64)
    second: str = Field(max_length=64)
    name: str = Field(min_length=1, max_length=120)

class TerminalInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)

class EnabledInput(BaseModel):
    enabled: bool

class AssignmentInput(BaseModel):
    personal_no: str | None = Field(default=None, max_length=64)

class LookupInput(BaseModel):
    uid: str = Field(max_length=64)

def create_app(registry, admin_token):
    if len(admin_token) < 32:
        raise ValueError("Administrator token must have at least 32 characters")
    app = FastAPI(title="SmartTerminal Central", version=VERSION,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def no_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def token(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        if credentials is None or len(credentials.credentials) > 256:
            raise HTTPException(401, "Unauthorized")
        return credentials.credentials

    def admin(value: str = Depends(token)):
        if not secrets.compare_digest(value.encode(), admin_token.encode()):
            raise HTTPException(403, "Forbidden")

    @app.get("/health")
    def health():
        return {"status": "ok", "version": VERSION}

    @app.get("/api/admin/cards", dependencies=[Depends(admin)])
    def cards():
        with registry.transaction() as db:
            return [dict(row) for row in db.execute(
                "SELECT c.id,c.name,c.enabled,substr(c.uid,-4) AS uid_suffix,a.personal_no FROM central_cards c LEFT JOIN card_assignments a ON a.card_id=c.id ORDER BY c.id")]

    @app.get("/api/admin/terminals", dependencies=[Depends(admin)])
    def terminals():
        with registry.transaction() as db:
            return [dict(row) for row in db.execute("SELECT t.id,t.name,t.enabled,datetime(c.last_seen,'unixepoch') AS last_seen,CASE WHEN t.enabled=0 THEN 'Gesperrt' WHEN c.last_seen IS NULL THEN 'Noch kein Kontakt' WHEN unixepoch()-c.last_seen BETWEEN 0 AND 60 THEN 'Online' ELSE 'Offline' END AS connection FROM terminals t LEFT JOIN terminal_contacts c ON c.terminal_id=t.id ORDER BY t.id")]

    @app.post("/api/admin/cards", status_code=201, dependencies=[Depends(admin)])
    def register(body: CardInput):
        try:
            return {"id": registry.register_card(body.first,body.second,body.name)}
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc

    @app.post("/api/admin/terminals", status_code=201, dependencies=[Depends(admin)])
    def provision(body: TerminalInput):
        try:
            ident, secret = registry.provision_terminal(body.name)
            return {"id":ident,"token":secret}
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc

    @app.patch("/api/admin/{kind}/{ident}", dependencies=[Depends(admin)])
    def enabled(kind: str, ident: int, body: EnabledInput):
        kinds = {"cards":"card","terminals":"terminal"}
        if kind not in kinds:
            raise HTTPException(404)
        try:
            registry.set_enabled(kinds[kind],ident,body.enabled)
        except ValueError as exc:
            raise HTTPException(404,str(exc)) from exc
        return {"enabled":body.enabled}

    @app.delete("/api/admin/terminals/{ident}", dependencies=[Depends(admin)])
    def delete_terminal(ident: int):
        try:
            registry.delete_terminal(ident)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ok": True}

    @app.put("/api/admin/terminals/{ident}/name", dependencies=[Depends(admin)])
    def rename(ident: int, body: TerminalInput):
        try:
            registry.rename_terminal(ident, body.name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    @app.post("/api/admin/terminals/{ident}/rotate", dependencies=[Depends(admin)])
    def rotate(ident: int):
        try:
            return {"token": registry.rotate_terminal(ident)}
        except ValueError as exc:
            raise HTTPException(404, "Unknown terminal") from exc

    @app.get("/api/terminal/status")
    def terminal_status(value: str = Depends(token)):
        try:
            return registry.terminal_status(value)
        except PermissionError as exc:
            raise HTTPException(403, "Forbidden") from exc

    @app.post("/api/terminal/lookup")
    def lookup(body: LookupInput, value: str = Depends(token)):
        try:
            return registry.lookup(value,body.uid)
        except PermissionError as exc:
            raise HTTPException(403,"Forbidden") from exc

    @app.get("/api/admin/audit", dependencies=[Depends(admin)])
    def audit():
        with registry.transaction() as db:
            return [dict(row) for row in db.execute(
                "SELECT action,target,created_at FROM audit ORDER BY id DESC LIMIT 100")]

    @app.post("/api/terminal/enrollment", status_code=201)
    def propose(body: CardInput, value: str = Depends(token)):
        try:
            return {"id": registry.propose(value, body.first, body.second, body.name)}
        except PermissionError:
            raise HTTPException(403, "Forbidden")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/admin/enrollment", dependencies=[Depends(admin)])
    def pending():
        with registry.transaction() as db:
            return [dict(row) for row in db.execute(
                "SELECT e.id,e.name,substr(e.uid,-4) AS uid_suffix,t.name AS terminal,e.created_at FROM enrollment e JOIN terminals t ON t.id=e.terminal_id ORDER BY e.id")]

    @app.post("/api/admin/enrollment/{ident}/{decision}", dependencies=[Depends(admin)])
    def decide(ident: int, decision: str):
        if decision not in ("approve", "reject"):
            raise HTTPException(404)
        try:
            registry.decide(ident, decision == "approve")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True}

    @app.put("/api/admin/cards/{ident}/assignment", dependencies=[Depends(admin)])
    def assignment(ident: int, body: AssignmentInput):
        try:
            registry.assign_card(ident, body.personal_no)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True}

    @app.post("/api/terminal/identify-card")
    def identify_card(body: LookupInput, value: str = Depends(token)):
        try:
            return registry.identify_card(value, body.uid)
        except PermissionError:
            raise HTTPException(403, "Forbidden")
        except ValueError:
            raise HTTPException(400, "Invalid UID")

    from app.central_ui import install_ui
    install_ui(app)
    return app

def factory():
    secret = Path(os.environ["SMARTTERMINAL_CENTRAL_TOKEN_FILE"]).read_text().strip()
    registry = Registry(Path(os.environ["SMARTTERMINAL_CENTRAL_DB"]))
    return create_app(registry,secret)
