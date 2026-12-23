"""Local NFC diagnostics only; never book or authenticate."""
import json
import os
import time
import secrets
import threading
from pathlib import Path
from app.plugins.readers import pcsc_uid

from app.plugins.central_nfc import check_card

VERSION = "1.7.0-dev"
CONFIG = Path("/var/lib/smartterminal-admin/nfc-reader.json")
STATUS = Path("/run/smartterminal-nfc/status.json")

def publish(**fields):
    temp = STATUS.with_suffix(".tmp")
    temp.write_text(json.dumps({"version": VERSION, "updated": time.time(), **fields}), encoding="utf-8")
    os.chmod(temp, 0o640)
    temp.replace(STATUS)

def monitor():
    from smartcard import scard
    rc, ctx = scard.SCardEstablishContext(scard.SCARD_SCOPE_SYSTEM)
    if rc != scard.SCARD_S_SUCCESS:
        raise RuntimeError("PC/SC context unavailable")
    try:
        rc, names = scard.SCardListReaders(ctx, [])
        if rc != scard.SCARD_S_SUCCESS or not names:
            publish(state="no_reader")
            time.sleep(2)
            return
        selected = os.environ.get("SMARTTERMINAL_NFC_READER")
        if CONFIG.exists():
            selected = json.loads(CONFIG.read_text())["reader"] or None
        if selected:
            names = [n for n in names if n == selected]
        if len(names) != 1:
            publish(state="select_reader", reader_count=len(names))
            time.sleep(2)
            return
        reader = names[0]
        present = False
        state = scard.SCARD_STATE_UNAWARE
        details = {}
        next_lookup = 0
        while True:
            rc, events = scard.SCardGetStatusChange(ctx, 1000, [(reader, state)])
            if rc == scard.SCARD_S_SUCCESS:
                _, state, atr = events[0]
                state &= ~scard.SCARD_STATE_CHANGED
                if state & (scard.SCARD_STATE_UNKNOWN | scard.SCARD_STATE_UNAVAILABLE):
                    publish(state="no_reader")
                    return
                if state & scard.SCARD_STATE_PRESENT:
                    if not present:
                        info = pcsc_uid(ctx, reader)
                        uid = info.get("UID", "")
                        details = {"uid_available": bool(uid),
                                   "uid_length": info.get("UID-Länge"),
                                   "possibly_random": len(uid.split()) == 4 and uid.startswith("08 "),
                                   "atr_available": bool(atr),
                                   "event_id": secrets.token_hex(16),
                                   "uid": uid}
                        next_lookup = 0
                    present = True
                elif state & scard.SCARD_STATE_EMPTY:
                    present = False
                    details = {}
            elif rc != scard.SCARD_E_TIMEOUT:
                publish(state="unavailable")
                return
            if present and time.monotonic() >= next_lookup:
                publish(state="card_present", reader=reader, **{**details, "central_status": "checking"})
                details["central_status"] = check_card(details.get("uid", ""))
                next_lookup = time.monotonic() + 5
            publish(state="card_present" if present else "waiting", reader=reader, **details)
    finally:
        scard.SCardReleaseContext(ctx)

def heartbeat():
    from app.central_client import CentralClient
    while True:
        try:
            data = json.loads(Path("/etc/smartterminal/central.json").read_text())
            with CentralClient(data["url"], data["token"], data.get("ca_file")) as client:
                client.status()
        except Exception:
            pass
        time.sleep(15)

def main():
    threading.Thread(target=heartbeat, daemon=True, name="central-heartbeat").start()
    while True:
        try:
            monitor()
        except Exception as exc:
            publish(state="unavailable", error=type(exc).__name__)
        time.sleep(2)

if __name__ == "__main__":
    main()
