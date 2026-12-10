"""Diagnostic adapters only. No booking, credential mapping or network access."""
from dataclasses import dataclass
from typing import Protocol
import re

VERSION = "1.3.0"

@dataclass(frozen=True)
class ReadEvent:
    source: str
    kind: str
    value: str
    simulated: bool

class Reader(Protocol):
    def read(self, value: str) -> ReadEvent: ...

class SimulatorReader:
    def read(self, value: str) -> ReadEvent:
        if value not in {"rfid", "nfc", "qr", "wifi", "bluetooth"}:
            raise ValueError("Unknown simulation type")
        return ReadEvent("simulator", value, "TEST-" + value.upper() + "-001", True)

class HIDReader:
    def read(self, value: str) -> ReadEvent:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError("Invalid reader input")
        return ReadEvent("rfid_hid", "card", value, False)

def pcsc_devices():
    try:
        from smartcard.System import readers
    except ImportError:
        return "pyscard nicht installiert", []
    try:
        return "PC/SC erreichbar", [str(r) for r in readers()][:32]
    except Exception:
        return "PC/SC nicht erreichbar", []

def self_test():
    return (SimulatorReader().read("nfc").simulated
            and HIDReader().read("001234").value == "001234")


def reader_id(name: str):
    from hashlib import sha256
    return sha256(name.encode("utf-8")).hexdigest()


from threading import Lock
_card_test_lock = Lock()


def pcsc_card_test(reader_name: str):
    """Observe PC/SC presence, ATR and optional reader-provided UID."""
    import time
    if not _card_test_lock.acquire(blocking=False):
        return {"Status": "Ein Kartentest läuft bereits"}
    context = None
    try:
        from smartcard import scard
        rc, context = scard.SCardEstablishContext(scard.SCARD_SCOPE_SYSTEM)
        if rc != scard.SCARD_S_SUCCESS:
            context = None
            return {"Status": "PC/SC-Kontext fehlgeschlagen", "Fehlercode": hex(rc & 0xffffffff)}
        rc, names = scard.SCardListReaders(context, [])
        if rc != scard.SCARD_S_SUCCESS:
            return {"Status": "Lesegeräteliste nicht verfügbar", "Fehlercode": hex(rc & 0xffffffff)}
        selected = next((n for n in names if reader_id(n) == reader_name or n == reader_name), None)
        if selected is None:
            return {"Status": "Lesegerät nicht verfügbar", "Anzahl Leser": str(len(names))}
        state = scard.SCARD_STATE_UNAWARE
        atr = None
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            rc, events = scard.SCardGetStatusChange(context, 250, [(selected, state)])
            if rc == scard.SCARD_E_TIMEOUT:
                continue
            if rc != scard.SCARD_S_SUCCESS:
                return {"Status": "PC/SC-Statusabfrage fehlgeschlagen", "Fehlercode": hex(rc & 0xffffffff)}
            _, state, data = events[0]
            state &= ~scard.SCARD_STATE_CHANGED
            if state & (scard.SCARD_STATE_UNKNOWN | scard.SCARD_STATE_UNAVAILABLE):
                return {"Status": "Lesegerät getrennt oder nicht verfügbar"}
            if state & scard.SCARD_STATE_PRESENT:
                atr = bytes(data).hex(" ").upper()
                break
        if atr is None:
            return {"Status": "Keine Karte innerhalb von 15 Sekunden erkannt"}
        result = {"Status": "Karte erkannt", "ATR": atr or "Nicht verfügbar",
                  "Kartenentfernung": "Nicht innerhalb von 10 Sekunden erkannt"}
        # Read-only PC/SC GET DATA pseudo-APDU; not supported by every reader/card.
        # Never use the returned identifier as proof of authentication.
        result.update(pcsc_uid(context, selected))
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            rc, events = scard.SCardGetStatusChange(context, 250, [(selected, state)])
            if rc == scard.SCARD_E_TIMEOUT:
                continue
            if rc != scard.SCARD_S_SUCCESS:
                result["Kartenentfernung"] = "Statusabfrage fehlgeschlagen"
                result["Fehlercode"] = hex(rc & 0xffffffff)
                break
            _, state, _ = events[0]
            state &= ~scard.SCARD_STATE_CHANGED
            if state & (scard.SCARD_STATE_UNKNOWN | scard.SCARD_STATE_UNAVAILABLE):
                result["Kartenentfernung"] = "Lesegerät nicht verfügbar"
                break
            if state & scard.SCARD_STATE_EMPTY:
                result["Kartenentfernung"] = "Erkannt"
                break
        return result
    except Exception as exc:
        return {"Status": "PC/SC-Kartentest fehlgeschlagen", "Fehlertyp": type(exc).__name__}
    finally:
        try:
            if context is not None:
                scard.SCardReleaseContext(context)
        finally:
            _card_test_lock.release()


def pcsc_uid(context, reader):
    """Return transient diagnostic UID information; never persist it."""
    from smartcard import scard
    handle = None
    try:
        rc, handle, protocol = scard.SCardConnect(
            context, reader, scard.SCARD_SHARE_SHARED,
            scard.SCARD_PROTOCOL_T0 | scard.SCARD_PROTOCOL_T1)
        if rc != scard.SCARD_S_SUCCESS:
            handle = None
            return {"UID-Status": "Kartenverbindung fehlgeschlagen",
                    "UID-Fehlercode": hex(rc & 0xffffffff)}
        rc, response = scard.SCardTransmit(
            handle, protocol, [0xFF, 0xCA, 0x00, 0x00, 0x00])
        if rc != scard.SCARD_S_SUCCESS:
            return {"UID-Status": "UID-Abfrage nicht verfügbar",
                    "UID-Fehlercode": hex(rc & 0xffffffff)}
        if len(response) < 2:
            return {"UID-Status": "Unvollständige Antwort"}
        sw = bytes(response[-2:]).hex().upper()
        uid = bytes(response[:-2])
        if sw != "9000" or not 1 <= len(uid) <= 32:
            return {"UID-Status": "Keine unterstützte UID geliefert",
                    "APDU-Status": sw}
        return {"UID-Status": "Lesegerät meldet Kartenkennung",
                "UID": uid.hex(" ").upper(),
                "UID-Länge": str(len(uid)) + " Byte",
                "Hinweis": "Kennung kann zufällig oder veränderlich sein; keine Authentifizierung"}
    except Exception as exc:
        return {"UID-Status": "UID-Abfrage fehlgeschlagen",
                "UID-Fehlertyp": type(exc).__name__}
    finally:
        if handle is not None:
            try:
                scard.SCardDisconnect(handle, scard.SCARD_LEAVE_CARD)
            except Exception:
                pass
