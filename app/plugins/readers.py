"""Diagnostic adapters only. No booking, credential mapping or network access."""
from dataclasses import dataclass
from typing import Protocol
import re

VERSION = "1.1.1"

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


def pcsc_card_test(reader_name: str):
    """Bounded presence/ATR diagnostic; no UID, writes or authentication."""
    import time
    from threading import Lock
    if not _card_test_lock.acquire(blocking=False):
        return {"Status": "Ein Kartentest läuft bereits"}
    try:
        from smartcard.System import readers
        from smartcard.Exceptions import NoCardException
        selected = next((r for r in readers() if reader_id(str(r)) == reader_name or str(r) == reader_name), None)
        if selected is None:
            return {"Status": "Lesegerät nicht verfügbar"}
        deadline = time.monotonic() + 15
        atr = None
        while time.monotonic() < deadline:
            connection = selected.createConnection()
            try:
                connection.connect()
                atr = bytes(connection.getATR()).hex(" ").upper()
            except NoCardException:
                time.sleep(0.25)
                continue
            finally:
                try:
                    connection.disconnect()
                except Exception:
                    pass
            break
        if atr is None:
            return {"Status": "Keine Karte innerhalb von 15 Sekunden erkannt"}
        deadline = time.monotonic() + 10
        removed = False
        while time.monotonic() < deadline:
            connection = selected.createConnection()
            try:
                connection.connect()
            except NoCardException:
                removed = True
                break
            finally:
                try:
                    connection.disconnect()
                except Exception:
                    pass
            time.sleep(0.25)
        return {"Status": "Karte erkannt", "ATR": atr,
                "Kartenentfernung": "Erkannt" if removed else "Nicht innerhalb von 10 Sekunden erkannt"}
    except Exception:
        return {"Status": "PC/SC-Kartentest fehlgeschlagen"}
    finally:
        _card_test_lock.release()


from threading import Lock
_card_test_lock = Lock()
