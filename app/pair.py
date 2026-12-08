"""Pair a terminal and save its device token without printing secrets."""
import argparse
import getpass
import os
from pathlib import Path
from urllib.parse import urlsplit
import httpx

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--name", default="SmartTerminal-01")
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--allow-http", action="store_true")
    args = parser.parse_args()
    url = urlsplit(args.url)
    if not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        parser.error("Use a server origin without credentials or path")
    if url.scheme != "https" and not (args.allow_http and url.scheme == "http"):
        parser.error("HTTPS required; HTTP is for isolated testing only")
    if args.token_file.exists():
        parser.error("Token file already exists; revoke old device before re-pairing")
    code = getpass.getpass("Pairing-Code: ").strip()
    if not 8 <= len(code) <= 20 or len(args.name) > 120:
        parser.error("Invalid pairing code or device name")
    os.umask(0o077)
    # Reserve the file before consuming the single-use pairing code.
    fd = os.open(args.token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    saved = False
    try:
        with os.fdopen(fd, "w") as out:
            with httpx.Client(base_url=args.url.rstrip("/") + "/api/", timeout=10, follow_redirects=False, trust_env=False) as client:
                response = client.post("terminals/pair", json={"pairingCode": code, "deviceName": args.name})
                response.raise_for_status()
                token = response.json()["deviceToken"]
                if not isinstance(token, str) or not token.startswith("octd_") or not 32 <= len(token) <= 256:
                    raise ValueError("Unexpected token format")
                out.write(token + "\n")
                out.flush()
                os.fsync(out.fileno())
                saved = True
                state = client.get("terminals/kiosk", headers={"Authorization": "Bearer " + token})
                state.raise_for_status()
                data = state.json()
                print("Gekoppelt:", data["terminal"]["name"])
                print("PIN verfuegbar:", data["pinAvailable"])
                print("Standort erforderlich:", data["requiresLocation"])
    except Exception:
        if not saved:
            args.token_file.unlink(missing_ok=True)
        raise SystemExit("Kopplung oder Statuspruefung fehlgeschlagen. Serverstatus pruefen; bei gespeichertem Token nicht erneut koppeln.") from None

if __name__ == "__main__":
    main()
