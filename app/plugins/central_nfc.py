"""Card recognition only, never authentication or booking."""
import json
from pathlib import Path
import httpx
from app.central_client import CentralClient
from app.plugins.cards import verified_uid

CONFIG = Path("/etc/smartterminal/central.json")

def check_card(uid, config_path=CONFIG, client_factory=CentralClient):
    try:
        uid = verified_uid(uid, uid)
    except (ValueError, TypeError):
        return "unsupported"
    try:
        config = json.loads(config_path.read_text())
        with client_factory(config["url"], config["token"], config.get("ca_file")) as client:
            return "recognized" if client.lookup(uid) else "not_recognized"
    except FileNotFoundError:
        return "not_configured"
    except httpx.HTTPStatusError as exc:
        return "terminal_denied" if exc.response.status_code in (401, 403) else "unavailable"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        return "unavailable"

def identify_card(uid, config_path=CONFIG, client_factory=CentralClient):
    try:
        uid = verified_uid(uid, uid)
        config = json.loads(config_path.read_text())
        with client_factory(config["url"], config["token"], config.get("ca_file")) as client:
            return client.identify_card(uid)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        return {"recognized": False, "personal_no": None}
